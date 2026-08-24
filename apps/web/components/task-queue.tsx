import type { AssignmentQueueItem } from "@rubricflow/types";
import Link from "next/link";

import { EmptyState } from "./request-state";
import { displayLabel, formatDate } from "../lib/display";

export function TaskQueue({ assignments }: { assignments: AssignmentQueueItem[] }) {
  if (!assignments.length) {
    return <EmptyState title="Queue is clear" detail="No tasks are assigned to you right now." />;
  }
  return (
    <div className="overflow-hidden rounded-xl border border-slate-800">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-900 text-slate-400">
          <tr><th className="p-3">Project</th><th className="p-3">Task</th><th className="p-3">Status</th><th className="p-3">Priority</th><th className="p-3">Assigned</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {assignments.map((assignment) => (
            <tr key={assignment.id}>
              <td className="p-3">{assignment.project_name}</td>
              <td className="p-3"><Link className="text-sky-400 hover:underline" href={`/annotator/assignments/${assignment.id}`}>{assignment.external_id}</Link></td>
              <td className="p-3">{displayLabel(assignment.status)}</td>
              <td className="p-3">{assignment.priority}</td>
              <td className="p-3">{formatDate(assignment.assigned_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
