import type { ReviewQueueItem } from "@rubricflow/types";
import Link from "next/link";

import { EmptyState } from "./request-state";
import { displayLabel, formatDateTime, userIdentity } from "../lib/display";

export function ReviewQueue({ reviews }: { reviews: ReviewQueueItem[] }) {
  if (!reviews.length) {
    return <EmptyState detail="No reviews match the current filters." title="Queue is clear" />;
  }
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-800">
      <table className="w-full min-w-[900px] text-left text-sm">
        <thead className="bg-slate-900 text-slate-400">
          <tr>
            <th className="p-3">Priority</th><th className="p-3">Task</th>
            <th className="p-3">Project</th><th className="p-3">Rubric</th>
            <th className="p-3">Annotator</th><th className="p-3">Submitted</th>
            <th className="p-3">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {reviews.map((review) => (
            <tr key={review.id}>
              <td className="p-3 font-semibold">{review.priority}</td>
              <td className="p-3"><Link className="text-sky-400 hover:underline" href={`/reviewer/reviews/${review.id}`}>{review.task_external_id}</Link></td>
              <td className="p-3">{review.project_name}</td>
              <td className="p-3">{review.rubric_name} · v{review.rubric_version}</td>
              <td className="p-3">{userIdentity({ display_name: review.annotator_display_name, username: review.annotator_username }, { includeUsername: true })}</td>
              <td className="p-3">{formatDateTime(review.submission_time)}</td>
              <td className="p-3">{displayLabel(review.decision || review.status)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
