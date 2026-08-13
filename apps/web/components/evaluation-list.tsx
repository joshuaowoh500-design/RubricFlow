import type { AdminEvaluationSummary } from "@rubricflow/types";
import Link from "next/link";

import { EmptyState } from "./request-state";

export function EvaluationList({ evaluations }: { evaluations: AdminEvaluationSummary[] }) {
  if (!evaluations.length) {
    return <EmptyState title="No evaluations" detail="Submitted and rejected evaluations will appear here." />;
  }
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-800">
      <table className="w-full min-w-[760px] text-left text-sm">
        <thead className="bg-slate-900 text-slate-400">
          <tr>
            <th className="p-3">Task</th>
            <th className="p-3">Annotator</th>
            <th className="p-3">Status</th>
            <th className="p-3">Completed</th>
            <th className="p-3">Batch</th>
            <th className="p-3">Rubric</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {evaluations.map((evaluation) => (
            <tr key={evaluation.id}>
              <td className="p-3">
                <Link className="text-sky-400 hover:underline" href={`/admin/evaluations/${evaluation.id}`}>
                  {evaluation.task_external_id}
                </Link>
              </td>
              <td className="p-3">{evaluation.annotator_display_name}<span className="block text-xs text-slate-400">@{evaluation.annotator_username}</span></td>
              <td className="p-3 capitalize">{evaluation.status}<span className="block text-xs text-slate-400">Review {evaluation.review_status ?? "none"}</span></td>
              <td className="p-3">{evaluation.completed_at ? new Date(evaluation.completed_at).toLocaleString() : "—"}</td>
              <td className="p-3 font-mono text-xs">{evaluation.batch_id || "—"}</td>
              <td className="p-3">v{evaluation.rubric_version}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
