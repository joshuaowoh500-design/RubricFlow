import type { ReviewComment, ReviewHistoryEntry } from "@rubricflow/types";

export function ReviewHistoryPanel({ comments, history }: { comments: ReviewComment[]; history: ReviewHistoryEntry[] }) {
  return (
    <section className="rounded-xl border border-slate-800 p-5">
      <h3 className="font-semibold">Review history</h3>
      <ol className="mt-4 space-y-3 text-sm">
        {history.map((entry) => <li className="rounded-lg bg-slate-900 p-3" key={entry.id}><span className="font-semibold capitalize">{entry.action}</span><span className="text-slate-400"> · {entry.previous_status || "unassigned"} → {entry.new_status} · {new Date(entry.created_at).toLocaleString()}</span></li>)}
      </ol>
      {comments.length ? <div className="mt-5 space-y-2"><h4 className="text-sm font-semibold">Immutable comments</h4>{comments.map((comment) => <blockquote className="border-l-2 border-sky-500 pl-3 text-sm text-slate-300" key={comment.id}>{comment.comment}<footer className="mt-1 text-xs text-slate-500">{comment.criterion_id ? `Criterion ${comment.criterion_id}` : "Overall"} · {new Date(comment.created_at).toLocaleString()}</footer></blockquote>)}</div> : null}
    </section>
  );
}
