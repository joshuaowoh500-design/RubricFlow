"use client";

import type { EvaluationNavigation } from "@rubricflow/types";

export function TaskNavigation({
  dirty,
  navigation,
}: {
  dirty: boolean;
  navigation: EvaluationNavigation | null;
}) {
  if (!navigation) return null;

  function navigate(assignmentId: string | null) {
    if (!assignmentId) return;
    if (dirty && !window.confirm("Your latest changes have not been saved. Leave this task?")) return;
    window.location.assign(`/annotator/assignments/${assignmentId}`);
  }

  return (
    <nav aria-label="Task queue navigation" className="sticky bottom-0 mt-6 flex items-center justify-between border-t border-slate-800 bg-slate-950/95 px-2 py-4 backdrop-blur">
      <button
        className="rounded-lg border border-slate-700 px-4 py-2 disabled:cursor-not-allowed disabled:opacity-40"
        disabled={!navigation.previous_assignment_id}
        onClick={() => navigate(navigation.previous_assignment_id)}
        type="button"
      >
        Previous
      </button>
      <p className="text-sm text-slate-400">
        Task {navigation.current_position} of {navigation.total_assignments}
      </p>
      <button
        className="rounded-lg border border-slate-700 px-4 py-2 disabled:cursor-not-allowed disabled:opacity-40"
        disabled={!navigation.next_assignment_id}
        onClick={() => navigate(navigation.next_assignment_id)}
        type="button"
      >
        Next
      </button>
    </nav>
  );
}
