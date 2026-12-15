import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { canManageOperations, canManageUsers, useAuth } from "../context/auth";
import { api, apiRequest } from "../lib/api";

type Status = "draft" | "approved" | "closed";
type Outcome = "purchase" | "no_purchase";
type OfferInput = {
  title: string; partner_name: string; partner_terms: string; price_cents: number;
};
type Offer = OfferInput & { id: string; status: Status };
type Booking = {
  id: string; cohort: "offer" | "holdout"; referral_code: string | null;
  outcome: Outcome | null; revenue_cents: number; direct_cost_cents: number; redeemed: boolean;
};
type Cohort = {
  enrolled: number; reconciled: number; purchases: number; revenue_cents: number;
  gross_profit_cents: number; redemptions: number; redeemed_revenue_cents: number;
};
type Summary = { offer: Cohort; holdout: Cohort };

const endpoint = "/opportunity-offers";
const offersKey = (companyId: string) => ["opportunity-offers", companyId] as const;
const panel = "min-w-0 rounded-lg border border-slate-200 bg-white p-4 sm:p-5";
const field = "mt-1 block w-full min-w-0 rounded-md border border-slate-300 px-3 py-2 text-sm";
const primary = "rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50";
const secondary = "rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50";
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const usd = (cents: number) => money.format(cents / 100);
const toCents = (input: FormDataEntryValue | null) => Math.round(Number(input) * 100);

function Feedback({ error }: { error: Error | null }) {
  return error ? <p role="alert" className="text-sm text-red-700">{error.message}</p> : null;
}

function OfferDraft({ onCreated }: { onCreated: (offer: Offer) => void }) {
  const create = useMutation({
    mutationFn: (body: OfferInput) => api.post<Offer>(endpoint, body),
    onSuccess: onCreated,
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    create.mutate({
      title: String(data.get("title")), partner_name: String(data.get("partner_name")),
      partner_terms: String(data.get("partner_terms")), price_cents: toCents(data.get("price")),
    }, { onSuccess: () => form.reset() });
  }

  return (
    <section className={panel} aria-labelledby="create-offer-heading">
      <h2 id="create-offer-heading" className="font-semibold">Draft a partner offer</h2>
      <p className="mt-1 text-sm text-slate-600">Confirm pricing and fulfillment with the partner before approval.</p>
      <form className="mt-4 grid gap-3" onSubmit={submit}>
        <label className="text-sm font-medium">Offer name
          <input name="title" className={field} required maxLength={120} />
        </label>
        <label className="text-sm font-medium">Partner business
          <input name="partner_name" className={field} required maxLength={120} />
        </label>
        <label className="text-sm font-medium">Partner price (USD)
          <input name="price" className={field} required type="number" step="0.01" min="0" max="1000000" />
        </label>
        <label className="text-sm font-medium">Offer and pickup terms
          <textarea name="partner_terms" className={field} required maxLength={500} rows={3}
            placeholder="Describe what is included and how the customer reserves or picks it up." />
        </label>
        <Feedback error={create.error} />
        <button type="submit" className={primary} disabled={create.isPending}>
          {create.isPending ? "Saving…" : "Create draft"}
        </button>
      </form>
    </section>
  );
}

function PilotResults({ offer, summary }: { offer: Offer; summary: Summary }) {
  const treatment = summary.offer;
  const holdout = summary.holdout;
  const comparisonReady = offer.status === "closed" &&
    [treatment, holdout].every((cohort) => cohort.enrolled > 0 && cohort.enrolled === cohort.reconciled);
  const metrics: [string, (c: Cohort) => string | number][] = [
    ["Enrolled bookings", (c) => c.enrolled],
    ["Reconciled bookings", (c) => c.reconciled],
    ["Partner purchases", (c) => c.purchases],
    ["Purchase rate (reconciled)", (c) => c.reconciled ? percent.format(c.purchases / c.reconciled) : "N/A"],
    ["Recorded net sales", (c) => usd(c.revenue_cents)],
    ["Recorded gross profit", (c) => usd(c.gross_profit_cents)],
  ];
  return (
    <section aria-labelledby="pilot-results" className={panel}>
      <h2 id="pilot-results" className="font-semibold">Pilot results</h2>
      <p className="mt-1 text-sm text-slate-600">
        Compare eligible, opted-in bookings offered the referral with bookings receiving the usual confirmation.
      </p>
      <table className="mt-3 w-full text-sm tabular-nums">
        <thead><tr className="border-b border-slate-200 text-left text-slate-600">
          <th scope="col" className="py-2 pr-2">Metric</th>
          <th scope="col" className="px-1 text-right">Offer</th>
          <th scope="col" className="pl-1 text-right">Holdout</th>
        </tr></thead>
        <tbody>
          {metrics.map(([label, format]) => (
            <tr key={label} className="border-b border-slate-100">
              <th scope="row" className="py-2 pr-2 text-left font-medium">{label}</th>
              <td className="px-1 text-right">{format(treatment)}</td>
              <td className="pl-1 text-right">{format(holdout)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-4 text-sm">
        <strong>Code redemptions:</strong> {treatment.redemptions} of {treatment.enrolled} offer-group bookings
        {" "}({usd(treatment.redeemed_revenue_cents)} in net sales).
        These are tracked sales, not incremental revenue.
      </p>
      <p className="mt-2 text-sm text-slate-700">
        {comparisonReady ? (
          <><strong>Observed gross profit difference per enrolled booking:</strong>{" "}
            {usd(treatment.gross_profit_cents / treatment.enrolled - holdout.gross_profit_cents / holdout.enrolled)}.
            {" "}Directional only. Small pilots or inconsistent matching can give misleading results.</>
        ) : "Close enrollment and reconcile every booking in both groups before comparing gross profit per booking."}
      </p>
    </section>
  );
}

function Reconcile({
  booking, offerId, onSaved,
}: { booking: Booking; offerId: string; onSaved: (booking: Booking) => void }) {
  const [outcome, setOutcome] = useState<Outcome | "">(booking.outcome ?? "");
  const save = useMutation({
    mutationFn: (data: FormData) => apiRequest<Booking>(
      `${endpoint}/${offerId}/bookings/${booking.id}/outcome`,
      { method: "PUT", body: {
        outcome,
        revenue_cents: outcome === "purchase" ? toCents(data.get("revenue")) : 0,
        direct_cost_cents: outcome === "purchase" ? toCents(data.get("cost")) : 0,
        redeemed_code: outcome === "purchase" ? String(data.get("redeemed_code") ?? "").trim() || null : null,
      } },
    ),
    onSuccess: onSaved,
  });
  return (
    <form className="mt-4 grid gap-3 border-t border-slate-200 pt-4"
      onSubmit={(e) => { e.preventDefault(); save.mutate(new FormData(e.currentTarget)); }}>
      <h3 className="text-sm font-semibold">Reconcile partner outcome</h3>
      <p className="text-sm text-slate-600">
        Use the same partner records and time window for both groups. Mark no purchase only after checking.
      </p>
      <label className="text-sm font-medium">Verified outcome
        <select className={field} value={outcome} required onChange={(e) => setOutcome(e.target.value as Outcome | "")}>
          <option value="">Select an outcome</option>
          <option value="purchase">Partner purchase</option>
          <option value="no_purchase">No partner purchase</option>
        </select>
      </label>
      {outcome === "purchase" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm font-medium">Net sale after discounts (USD)
            <input name="revenue" className={field} type="number" step="0.01" min="0" max="1000000"
              required defaultValue={booking.outcome === "purchase" ? booking.revenue_cents / 100 : ""} />
          </label>
          <label className="text-sm font-medium">Direct fulfillment costs (USD)
            <input name="cost" className={field} type="number" step="0.01" min="0" max="1000000"
              required defaultValue={booking.outcome === "purchase" ? booking.direct_cost_cents / 100 : ""} />
          </label>
          {booking.cohort === "offer" && (
            <label className="text-sm font-medium sm:col-span-2">Code reported by partner (if redeemed)
              <input name="redeemed_code" className={field} pattern="[0-9a-fA-F]{20}" maxLength={20}
                defaultValue={booking.redeemed ? booking.referral_code ?? "" : ""} />
            </label>
          )}
        </div>
      )}
      <Feedback error={save.error} />
      {save.isSuccess && <p role="status" className="text-sm text-green-800">Partner outcome saved.</p>}
      <button type="submit" className={primary} disabled={save.isPending}>
        {save.isPending ? "Saving…" : booking.outcome ? "Update outcome" : "Save outcome"}
      </button>
    </form>
  );
}

function BookingPanel({ offer, refresh }: { offer: Offer; refresh: () => void }) {
  const [reference, setReference] = useState("");
  const [consent, setConsent] = useState(false);
  const [booking, setBooking] = useState<Booking | null>(null);
  const find = useMutation({
    mutationFn: (action: "enroll" | "lookup") => api.post<Booking>(
      `${endpoint}/${offer.id}/bookings${action === "lookup" ? "/lookup" : ""}`,
      { booking_reference: reference.trim(), ...(action === "enroll" && { customer_opted_in: consent }) },
    ),
    onMutate: () => setBooking(null),
    onSuccess: (value) => { setBooking(value); setConsent(false); refresh(); },
  });

  return (
    <section className={panel} aria-labelledby="pilot-booking">
      <h2 id="pilot-booking" className="font-semibold">Pilot booking</h2>
      <form className="mt-3 grid gap-3" onSubmit={(e) => {
        e.preventDefault();
        const submitter = (e.nativeEvent as SubmitEvent).submitter;
        if (submitter?.getAttribute("value") === "enroll") find.mutate("enroll");
        else find.mutate("lookup");
      }}>
        <label className="text-sm font-medium">Opaque booking reference
          <input className={field} required pattern={"[a-zA-Z0-9][a-zA-Z0-9_\\-]{2,79}"} maxLength={80}
            value={reference} onChange={(e) => {
              setReference(e.target.value); setBooking(null); setConsent(false); find.reset();
            }} disabled={find.isPending} />
        </label>
        <p className="text-sm text-slate-600">Use a code from your existing booking records, not a name, email or phone number.</p>
        {offer.status === "approved" && (
          <label className="flex items-start gap-2 text-sm">
            <input className="mt-1" type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            This booking is eligible, and I recorded the customer's opt-in to participate and reconcile its outcome with the named partner.
          </label>
        )}
        <div className="flex flex-wrap gap-2">
          <button type="submit" value="lookup" className={secondary} disabled={find.isPending}>Look up booking</button>
          {offer.status === "approved" && (
            <button type="submit" value="enroll" className={primary} disabled={!consent || find.isPending}>Enroll booking</button>
          )}
        </div>
        {find.isPending && <p role="status" className="text-sm">Loading booking…</p>}
        <Feedback error={find.error} />
      </form>
      {booking && (
        <div className="mt-4">
          <div className="rounded-md bg-slate-50 p-3 text-sm" role="status">
            {booking.cohort === "holdout" ? (
              <><strong>Holdout group.</strong> Send the usual booking confirmation. Do not send this offer.</>
            ) : offer.status === "approved" ? (
              <><strong>Offer group.</strong> Share the approved offer with the customer using your normal workflow.
                <p className="mt-1">Referral code: <code className="break-all font-semibold">{booking.referral_code}</code></p></>
            ) : <><strong>Offer group.</strong> Enrollment is closed. Do not distribute new offers.</>}
          </div>
          <Reconcile key={booking.id} booking={booking} offerId={offer.id} onSaved={(saved) => {
            setBooking(saved); refresh();
          }} />
        </div>
      )}
    </section>
  );
}

function OfferWorkspace({ offer, canApprove, companyId }: {
  offer: Offer; canApprove: boolean; companyId: string;
}) {
  const queryClient = useQueryClient();
  const rootKey = offersKey(companyId);
  const summaryKey = [...rootKey, offer.id, "summary"] as const;
  const refresh = () => { void queryClient.invalidateQueries({ queryKey: summaryKey }); };
  const summary = useQuery({
    queryKey: summaryKey, queryFn: () => api.get<Summary>(`${endpoint}/${offer.id}/summary`),
    enabled: offer.status !== "draft",
  });
  const [confirmed, setConfirmed] = useState(false);
  const [closing, setClosing] = useState(false);
  const stage = useMutation({
    mutationFn: (action: "approve" | "close") => api.post<Offer>(`${endpoint}/${offer.id}/${action}`, {}),
    onSuccess: (updated) => {
      queryClient.setQueryData<Offer[]>(rootKey, (previous) =>
        previous?.map((row) => row.id === updated.id ? updated : row));
      setClosing(false);
      void queryClient.invalidateQueries({ queryKey: rootKey, exact: true });
    },
  });
  return (
    <div className="grid min-w-0 content-start gap-4">
      <section className={panel} aria-labelledby="selected-offer">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h2 id="selected-offer" className="break-words text-lg font-semibold [overflow-wrap:anywhere]">{offer.title}</h2>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium capitalize">{offer.status}</span>
        </div>
        <p className="mt-1 text-sm font-medium [overflow-wrap:anywhere]">{offer.partner_name} · {usd(offer.price_cents)}</p>
        <p className="mt-2 whitespace-pre-wrap text-sm text-slate-600 [overflow-wrap:anywhere]">{offer.partner_terms}</p>
        {offer.status === "draft" && (
          <div className="mt-4 grid gap-3 border-t border-slate-200 pt-4">
            <p className="text-sm">Enrollment stays locked until an owner or admin approves the offer.</p>
            {canApprove && (
              <>
                <label className="flex items-start gap-2 text-sm">
                  <input className="mt-1" type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                  The partner agreed to the price and terms, and we agreed how to reconcile both groups.
                </label>
                <button className={primary} disabled={!confirmed || stage.isPending}
                  onClick={() => stage.mutate("approve")}>Approve offer</button>
              </>
            )}
          </div>
        )}
        {offer.status === "approved" && canApprove && (
          <div className="mt-4">
            {!closing ? <button className={secondary} onClick={() => setClosing(true)}>Close enrollment</button> : (
              <div className="grid gap-2">
                <p className="text-sm">No new bookings can enroll after closing. You can still reconcile existing bookings.</p>
                <div className="flex flex-wrap gap-2">
                  <button className={primary} disabled={stage.isPending} onClick={() => stage.mutate("close")}>Confirm close</button>
                  <button className={secondary} disabled={stage.isPending} onClick={() => setClosing(false)}>Keep open</button>
                </div>
              </div>
            )}
          </div>
        )}
        <Feedback error={stage.error} />
      </section>
      {offer.status !== "draft" && (
        <>
          <BookingPanel offer={offer} refresh={refresh} />
          {summary.isPending && <p role="status" className="text-sm">Loading pilot results…</p>}
          <Feedback error={summary.error} />
          {summary.data && <PilotResults offer={offer} summary={summary.data} />}
        </>
      )}
    </div>
  );
}

function Pilot({ canApprove, companyId }: { canApprove: boolean; companyId: string }) {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState("");
  const [drafting, setDrafting] = useState(false);
  const rootKey = offersKey(companyId);
  const offers = useQuery({ queryKey: rootKey, queryFn: () => api.get<Offer[]>(endpoint) });
  const selected = offers.data?.find((offer) => offer.id === selectedId) ?? offers.data?.[0];
  return (
    <div className="mx-auto max-w-6xl text-slate-900">
      <header className="mb-5">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">Partner referral pilot</p>
        <h1 className="mt-1 text-xl font-bold tracking-tight">Opportunity Engine</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-600">
          Test a referral with a marine partner without replacing your booking or POS system.
          HarborIQ does not send offers, transfer customer contact details, or process purchases.
        </p>
      </header>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(17rem,0.75fr)_minmax(0,1.25fr)]">
        <div className="grid min-w-0 gap-4">
          <section aria-labelledby="offers" className={panel}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="offers" className="font-semibold">Pilot offers</h2>
              {selected && (
                <button className={secondary} type="button" aria-expanded={drafting}
                  onClick={() => setDrafting((open) => !open)}>
                  {drafting ? "Cancel new offer" : "New offer"}
                </button>
              )}
            </div>
            {offers.isPending && <p role="status" className="mt-2 text-sm">Loading offers…</p>}
            <Feedback error={offers.error} />
            {offers.data?.length === 0 && <p className="mt-2 text-sm text-slate-600">No offers yet. Start with one partner and one offer.</p>}
            {selected && (
              <label className="mt-3 block text-sm font-medium">Review an offer
                <select className={field} value={selected.id} onChange={(e) => setSelectedId(e.target.value)}>
                  {offers.data?.map((offer) => (
                    <option key={offer.id} value={offer.id}>{offer.title} ({offer.status})</option>
                  ))}
                </select>
              </label>
            )}
          </section>
          {(offers.data?.length === 0 || drafting) && (
            <OfferDraft onCreated={(offer) => {
              queryClient.setQueryData<Offer[]>(rootKey, (previous) => [offer, ...(previous ?? [])]);
              setSelectedId(offer.id);
              setDrafting(false);
              void queryClient.invalidateQueries({ queryKey: rootKey, exact: true });
            }} />
          )}
        </div>
        {selected && <OfferWorkspace key={selected.id} offer={selected} canApprove={canApprove} companyId={companyId} />}
      </div>
    </div>
  );
}

export function OpportunityEnginePage() {
  const { user } = useAuth();
  if (!user || !canManageOperations(user.role)) {
    return <p role="alert" className="text-sm">The Opportunity Engine is limited to owners, admins, and office staff.</p>;
  }
  return <Pilot key={user.company_id} companyId={user.company_id} canApprove={canManageUsers(user.role)} />;
}
