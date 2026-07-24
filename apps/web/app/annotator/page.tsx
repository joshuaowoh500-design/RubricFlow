"use client";

import type { AssignmentQueueItem, Page } from "@rubricflow/types";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../components/dashboard-shell";
import { ErrorState, LoadingState } from "../../components/request-state";
import { TaskQueue } from "../../components/task-queue";
import { apiRequest } from "../../lib/auth";

export default function AnnotatorDashboard() {
  const [assignments, setAssignments] = useState<AssignmentQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<Page<AssignmentQueueItem>>("/annotator/assignments")
      .then((result) => setAssignments(result.items))
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load assignments."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <DashboardShell title="Annotator task queue">
      <h2 className="text-2xl font-semibold">Assigned work</h2>
      <p className="mt-2 text-slate-400">Open a task to evaluate its source data. Returned work includes reviewer feedback and must be resubmitted after correction.</p>
      <div className="mt-6">{loading ? <LoadingState /> : <TaskQueue assignments={assignments} />}</div>
      {error ? <div className="mt-6"><ErrorState message={error} /></div> : null}
    </DashboardShell>
  );
}
