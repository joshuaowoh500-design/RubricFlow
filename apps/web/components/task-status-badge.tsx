import type { TaskStatus } from "@rubricflow/types";

import { displayLabel } from "../lib/display";

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  return (
    <span className="rounded-full bg-slate-800 px-2 py-1 text-xs uppercase text-slate-200">
      {displayLabel(status)}
    </span>
  );
}
