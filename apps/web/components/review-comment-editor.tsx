import type { CriterionSnapshot } from "@rubricflow/types";

export type PendingReviewComment = { criterion_id: string | null; comment: string };

export function ReviewCommentEditor({
  criteria,
  comments,
  disabled,
  onChange,
  onSave,
  saving,
}: {
  criteria: CriterionSnapshot[];
  comments: PendingReviewComment[];
  disabled: boolean;
  onChange: (comments: PendingReviewComment[]) => void;
  onSave: () => void;
  saving: boolean;
}) {
  function update(index: number, field: keyof PendingReviewComment, value: string | null) {
    onChange(comments.map((comment, item) => item === index ? { ...comment, [field]: value } : comment));
  }
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
      <div className="flex items-center justify-between gap-3">
        <div><h3 className="font-semibold">Reviewer comments</h3><p className="mt-1 text-sm text-slate-400">Comments are append-only and become locked with the decision.</p></div>
        <button className="rounded-lg border border-slate-700 px-3 py-2 text-sm disabled:opacity-50" disabled={disabled} onClick={() => onChange([...comments, { criterion_id: null, comment: "" }])} type="button">Add comment</button>
      </div>
      <div className="mt-4 space-y-3">
        {comments.map((comment, index) => (
          <div className="grid gap-2 sm:grid-cols-[14rem_1fr_auto]" key={index}>
            <select aria-label={`Comment ${index + 1} criterion`} className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" disabled={disabled} onChange={(event) => update(index, "criterion_id", event.target.value || null)} value={comment.criterion_id || ""}>
              <option value="">Overall evaluation</option>{criteria.map((criterion) => <option key={criterion.id} value={criterion.id}>{criterion.name}</option>)}
            </select>
            <textarea aria-label={`Comment ${index + 1}`} className="min-h-20 rounded-lg border border-slate-700 bg-slate-950 p-3" disabled={disabled} onChange={(event) => update(index, "comment", event.target.value)} value={comment.comment} />
            <button className="text-sm text-rose-300 disabled:opacity-50" disabled={disabled} onClick={() => onChange(comments.filter((_, item) => item !== index))} type="button">Remove</button>
          </div>
        ))}
      </div>
      <button className="mt-4 rounded-lg bg-slate-700 px-4 py-2 text-sm font-semibold disabled:opacity-50" disabled={disabled || saving || !comments.some((item) => item.comment.trim())} onClick={onSave} type="button">{saving ? "Saving…" : "Save comments"}</button>
    </section>
  );
}
