import type { ReviewDecision } from "@rubricflow/types";

export function ReviewActionDialog({ action, busy, onCancel, onConfirm, reason, onReasonChange }: { action: ReviewDecision | null; busy: boolean; onCancel: () => void; onConfirm: () => void; reason: string; onReasonChange: (value: string) => void }) {
  if (!action) return null;
  const title = action === "returned" ? "Return for correction" : action === "approved" ? "Approve evaluation" : "Reject evaluation";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4" role="presentation">
      <section aria-modal="true" className="w-full max-w-lg rounded-xl border border-slate-700 bg-slate-950 p-6" role="dialog">
        <h2 className="text-xl font-semibold">{title}</h2>
        <p className="mt-2 text-sm text-slate-400">This decision is recorded permanently in the review history.</p>
        {action === "returned" ? <textarea aria-label="Return reason" className="mt-4 min-h-28 w-full rounded-lg border border-slate-700 bg-slate-900 p-3" onChange={(event) => onReasonChange(event.target.value)} placeholder="Explain what the annotator must correct" value={reason} /> : null}
        <div className="mt-5 flex justify-end gap-3"><button className="rounded-lg border border-slate-700 px-4 py-2" disabled={busy} onClick={onCancel} type="button">Cancel</button><button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50" disabled={busy || (action === "returned" && !reason.trim())} onClick={onConfirm} type="button">{busy ? "Recording…" : "Confirm"}</button></div>
      </section>
    </div>
  );
}
