"""Application configuration (pydantic-settings)."""
from typing import Annotated

from cryptography.fernet import Fernet
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Obvious placeholder so a real deployment cannot accidentally ship with it.
# >=32 bytes because HS256 keys shorter than the digest weaken the MAC (RFC 7518 §3.2).
DEV_JWT_SECRET = "dev-only-insecure-secret-change-me-before-deploying"  # noqa: S105 -- documented dev-only placeholder, not a real secret
MIN_JWT_SECRET_BYTES = 32

# Generated fresh at process start -- never a fixed value baked into source --
# used only when APP_ENV=development and MFA_ENCRYPTION_KEY is unset, so
# `users.mfa_secret_enc` encryption works out of the box locally without
# requiring every developer to generate their own key. Never used outside dev
# (enforced by `_require_strong_mfa_key_outside_development` below). A prior
# revision hardcoded a fixed key here; that static value is never used for
# anything beyond this repo's own dev fixtures, but a static high-entropy
# secret in source is a bad pattern regardless, so it's generated at runtime
# instead. Trade-off: restarting the dev server invalidates any MFA secret
# previously encrypted with the prior process's key -- acceptable for local
# dev, where re-enrolling MFA is a one-click action.
DEV_MFA_ENCRYPTION_KEY = Fernet.generate_key().decode()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"

    # App role (RLS-enforced) — used for tenant-scoped request handling.
    database_url: str = (
        "postgresql+psycopg://harboriq_app:harboriq_app_pass@localhost:5432/harboriq"
    )
    # Service role (BYPASSRLS) — webhook resolution, public-token lookup, maintenance.
    service_database_url: str = (
        "postgresql+psycopg://harboriq_service:harboriq_service_pass@localhost:5432/harboriq"
    )

    stripe_api_key: str = ""
    stripe_webhook_secret: str = ""

    # --- Crypto payments (Phase 18) ---
    # Disabled by default: no API route creates a provider checkout until the
    # explicit feature flag is on AND Stripe is configured.  An empty
    # CRYPTO_WEBHOOK_SECRET follows the established webhook safety policy:
    # development accepts local synthetic events with a warning, while every
    # non-development environment fail-closes with a 503 rather than trusting
    # an unsigned financial event.  HarborIQ is never an on-chain custodian;
    # Stripe (or a future licensed provider) handles stablecoin checkout and
    # settlement.
    crypto_payments_enabled: bool = False
    crypto_webhook_secret: str = ""

    # --- Asset tokenization (Track X1; formerly "Phase 19") ---
    # Disabled by default: this compliance-sensitive feature records only a
    # draft intent to tokenize a marine asset, pending outside securities
    # counsel review. It MUST NOT be enabled in a real deployment without
    # that review; migration 0021 independently restricts every record to
    # status='draft' and the API exposes no issuance or transfer operation.
    asset_tokenization_enabled: bool = False

    # --- Auth ---
    # HS256 shared secret for signing access tokens. Refresh tokens are opaque
    # random strings stored hashed in user_sessions, so they do not use this.
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "harboriq"
    # Short access-token TTL bounds the window in which a revoked session's
    # access token still works (see README, "Auth").
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    password_reset_ttl_minutes: int = 60
    password_min_length: int = 12

    # --- Account lockout / rate limiting ---
    # After this many consecutive bad passwords, the account is locked for
    # `login_lockout_minutes` even against the correct password (see README,
    # "Auth" / "Known gaps"). Deliberately generous enough not to lock out a
    # user who fat-fingers a password a couple of times, tight enough to make
    # online guessing impractical.
    login_max_failed_attempts: int = 5
    login_lockout_minutes: int = 15
    # Redis-backed, per-IP fixed-window limiter — see `app/core/rate_limit.py`.
    # Phase 16: replaced the old in-process dict/threading.Lock implementation
    # so the limit is shared and consistent across every app process/pod
    # rather than reset per-instance. Thresholds/behavior unchanged from the
    # original in-process version.
    rate_limit_requests_per_window: int = 10
    rate_limit_window_seconds: int = 60
    # Location-ping is authenticated and keyed per-user (not IP). The staff
    # web app pings about once every 3 minutes (see useLocationPing.ts), so
    # 30/minute is still ~90x headroom for legitimate GPS retries while
    # stopping a compromised session from flooding spoofed coordinates onto
    # the dispatch board (marine threat model Scenario 2, 2026-08-11).
    location_ping_rate_limit_per_window: int = 30
    location_ping_rate_limit_window_seconds: int = 60
    # Implied ground speed above this (km/h) between consecutive pings is
    # flagged as anomalous. 250 km/h is well above highway/boat speeds and
    # GPS noise, well below aircraft teleport-spoofs. Flagged, not rejected
    # — legitimate cold-start GPS jumps still land, they just surface a flag.
    location_ping_max_plausible_speed_kmh: float = 250.0
    # Only run the speed check when the prior ping is this fresh; older gaps
    # are treated as a new trip (device off overnight, flight, etc.).
    location_ping_plausibility_window_seconds: int = 2 * 60 * 60
    # Offline field-queue replay age (marine threat model Scenario 3).
    # client_queued_at older than the hard max is rejected; ages above the
    # warn threshold are accepted but structured-logged for ops review.
    offline_queue_max_age_seconds: int = 14 * 24 * 60 * 60  # 14 days hard reject
    offline_queue_warn_age_seconds: int = 72 * 60 * 60  # 72h warn
    # Allow a small future skew for client clocks that run slightly fast.
    offline_queue_future_skew_seconds: int = 5 * 60

    # --- Invite tokens ---
    invite_ttl_hours: int = 24 * 7

    # --- Redis (Phase 16) ---
    # Backs the distributed rate limiter (app/core/rate_limit.py) and is the
    # Celery broker + result backend (app/core/celery_app.py). Defaults to a
    # local dev Redis on the standard port; docker-compose.yml's `redis`
    # service and DEPLOYMENT.md both use this same default in-cluster.
    redis_url: str = "redis://localhost:6379/0"

    # --- MFA / TOTP (Phase 16) ---
    # Fernet symmetric key (44-char urlsafe-base64, e.g. via
    # `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`)
    # used to encrypt `users.mfa_secret_enc` at rest — see app/core/crypto.py.
    # Empty in development: a deterministic, obviously-insecure dev-only key
    # is substituted so MFA enrollment works out of the box locally, mirroring
    # the `DEV_JWT_SECRET` pattern above. Non-development environments MUST
    # set a real key (enforced below, same validator style as jwt_secret).
    mfa_encryption_key: str = ""

    # --- Off-host database backups (Phase 16) ---
    # All empty by default => `scripts/backup_db_s3.sh` runs local-only (pg_dump
    # + gzip to BACKUP_OUTPUT_DIR), mirroring the smtp_host/twilio_account_sid
    # graceful-degrade pattern above. Setting all three of
    # BACKUP_S3_BUCKET/AWS credentials (via the AWS CLI's own standard env
    # vars or an attached IAM role) turns on an additional `aws s3 cp` push
    # of each local dump to off-host, off-provider storage. Not consumed by
    # pydantic-settings directly (the backup script is a standalone shell
    # script, not part of the FastAPI app), documented here for discoverability.
    backup_s3_bucket: str = ""
    backup_s3_prefix: str = "harboriq-backups"

    # --- Email transport ---
    # Empty smtp_host (the dev default) means "console transport": send_email
    # logs the message instead of dialing out, mirroring stripe_billing.py's
    # graceful degrade when stripe_api_key is unset. Setting smtp_host turns
    # on real delivery via smtplib.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    email_from_address: str = "no-reply@harboriq.app"
    # The FRONTEND's origin (Vite dev server in development) — used to build
    # absolute links in emails, e.g. /accept-invite/:token and /pay/:token.
    # The API itself never renders these pages.
    app_base_url: str = "http://localhost:5173"

    # --- Auth cookie deployment shape ---
    # Defaults preserve the existing local/dev contract exactly. Deployments
    # that serve the API behind a path-prefixing reverse proxy (the cookie
    # Path no longer matches the browser-visible URL), or on hosts that only
    # forward `__Host-`-prefixed cookies, can override via env:
    #   REFRESH_COOKIE_NAME=__Host-refresh_token
    #   AUTH_COOKIE_PATH=/
    #   CSRF_COOKIE_NAME=__Host-csrf_token
    # Note `__Host-` names additionally require Secure (true outside
    # development) and forbid a Domain attribute (never set here).
    refresh_cookie_name: str = "refresh_token"
    auth_cookie_path: str = "/api/v1/auth"
    csrf_cookie_name: str = "csrf_token"

    # --- Marketing leads (public GTM / trial signup) ---
    # Destination for internal "new trial signup" notifications. Empty means
    # store the lead but skip the notify email (console-transport still logs
    # if SMTP is also unset and a notify is attempted with a non-empty to).
    marketing_lead_notify_to: str = "coryelliott19@icloud.com"
    # Bearer token for GET /api/v1/public/leads (platform admin list). Empty
    # disables the list endpoint (always 401) — set a long random value in
    # every real deployment that needs to read leads via API.
    marketing_leads_admin_token: str = ""
    # Public POST /public/leads anti-abuse (per IP, Redis fixed window).
    marketing_lead_rate_limit_per_window: int = 5
    marketing_lead_rate_limit_window_seconds: int = 600

    # --- Public AI demo (no engine configured; never uses tenant data) ---
    # Separate from auth JWTs. Empty disables session minting/chat.
    ai_demo_secret: str = ""
    ai_demo_session_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    ai_demo_message_limit: int = Field(default=5, ge=1, le=100)
    ai_demo_max_message_chars: int = Field(default=2000, ge=1, le=10000)
    ai_demo_max_history_messages: int = Field(default=10, ge=0, le=20)
    ai_demo_max_history_chars: int = Field(default=10000, ge=1, le=40000)
    ai_demo_session_mints_per_ip: int = Field(default=5, ge=1, le=100)
    ai_demo_chat_requests_per_ip: int = Field(default=20, ge=1, le=1000)
    ai_demo_chat_requests_global: int = Field(default=200, ge=1, le=10000)
    ai_demo_rate_window_seconds: int = Field(default=600, ge=1, le=3600)

    # Consent-gated, anonymous daily event counts; uses AI_DEMO_SECRET only
    # for HMAC limiter keys. No individual event records or metadata.
    marketing_events_requests_per_ip: int = Field(default=60, ge=1, le=1000)
    marketing_events_requests_global: int = Field(default=5000, ge=1, le=100000)
    marketing_events_window_seconds: int = Field(default=60, ge=1, le=3600)
    marketing_events_retention_days: int = Field(default=30, ge=1, le=30)

    # --- SMS transport (Phase 11) ---
    # Empty twilio_account_sid (the dev default) means "console transport":
    # app/services/sms.py logs the message instead of calling out, mirroring
    # smtp_host's exact graceful-degrade pattern above. Setting all three of
    # TWILIO_ACCOUNT_SID/TWILIO_AUTH_TOKEN/TWILIO_FROM_NUMBER turns on real
    # delivery via a plain httpx POST to the Twilio REST API -- no `twilio`
    # PyPI SDK dependency, since httpx is already a dependency and a single
    # REST call is all sending a message requires.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # --- Observability ---
    # Empty (the default) means "Sentry is off": app/core/observability.py
    # never calls sentry_sdk.init(), mirroring the exact graceful-degrade
    # pattern stripe_billing.py and email.py already use for their own
    # optional external dependency (no API key/SMTP host configured -> the
    # feature is simply skipped, never an error). Setting SENTRY_DSN turns
    # on error/performance reporting with zero other code changes.
    sentry_dsn: str = ""
    # Shared secret that must be presented as `Authorization: Bearer <token>`
    # to scrape GET /metrics. Empty is allowed ONLY in development (open
    # scrape for local Prometheus). Outside development the process refuses
    # to start without a non-empty value — same fail-closed style as
    # JWT_SECRET — so a forgotten env var cannot leave the route inventory
    # and traffic-shape counters on a public listener. Prometheus scrapers
    # support this natively via `authorization.credentials` /
    # `bearer_token_file` in scrape_configs (see docs/DEPLOYMENT.md).
    metrics_token: str = ""

    # --- CORS ---
    # Comma-separated in the env var (CORS_ALLOW_ORIGINS); defaults to the
    # Vite dev server so `npm run dev` works against a local API out of the
    # box. Production deployments must set this explicitly.
    # NoDecode tells pydantic-settings not to JSON-decode this env var before
    # validation runs — without it, a plain comma-separated string like
    # "http://a,http://b" fails as invalid JSON before our splitter ever sees
    # it. The before-validator below does the actual comma-splitting.
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    @model_validator(mode="before")
    @classmethod
    def _split_cors_allow_origins(cls, data):
        if isinstance(data, dict):
            raw = data.get("cors_allow_origins")
            if isinstance(raw, str):
                data["cors_allow_origins"] = [
                    origin.strip() for origin in raw.split(",") if origin.strip()
                ]
        return data

    @model_validator(mode="after")
    def _validate_ai_demo_secret(self) -> "Settings":
        if self.ai_demo_secret and (
            len(self.ai_demo_secret.encode()) < 32 or self.ai_demo_secret == self.jwt_secret
        ):
            raise ValueError("AI_DEMO_SECRET must be a separate random secret of at least 32 bytes")
        return self

    @model_validator(mode="after")
    def _require_strong_jwt_secret_outside_development(self) -> "Settings":
        if self.app_env == "development":
            return self
        if self.jwt_secret in ("", DEV_JWT_SECRET):
            raise ValueError(
                "JWT_SECRET must be set to a strong random value when "
                f"APP_ENV={self.app_env!r} (try: openssl rand -hex 32)"
            )
        if len(self.jwt_secret.encode()) < MIN_JWT_SECRET_BYTES:
            raise ValueError(
                f"JWT_SECRET must be at least {MIN_JWT_SECRET_BYTES} bytes"
            )
        return self

    @model_validator(mode="after")
    def _require_strong_mfa_key_outside_development(self) -> "Settings":
        if self.app_env == "development":
            return self
        if self.mfa_encryption_key in ("", DEV_MFA_ENCRYPTION_KEY):
            raise ValueError(
                "MFA_ENCRYPTION_KEY must be set to a real Fernet key when "
                f"APP_ENV={self.app_env!r} (try: python -c \"from cryptography.fernet "
                'import Fernet; print(Fernet.generate_key().decode())\")'
            )
        return self

    @model_validator(mode="after")
    def _require_metrics_token_outside_development(self) -> "Settings":
        if self.app_env == "development":
            return self
        if not self.metrics_token or not self.metrics_token.strip():
            raise ValueError(
                "METRICS_TOKEN must be set to a non-empty shared secret when "
                f"APP_ENV={self.app_env!r} (try: openssl rand -hex 32). "
                "Prometheus scrapers pass it via authorization.credentials / "
                "bearer_token_file — see docs/DEPLOYMENT.md."
            )
        if len(self.metrics_token.encode()) < 16:
            raise ValueError(
                "METRICS_TOKEN must be at least 16 bytes outside development"
            )
        return self

    @property
    def effective_mfa_encryption_key(self) -> str:
        """The Fernet key to actually use: configured value, or the fixed
        dev-only placeholder when running locally with none set."""
        return self.mfa_encryption_key or DEV_MFA_ENCRYPTION_KEY


settings = Settings()
