"use client";

import type { Assignment, Project, Task } from "@rubricflow/types";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { ErrorState, LoadingState } from "../../../../components/request-state";
import { apiRequest } from "../../../../lib/auth";

type AssignedTask = { assignment: Assignment; task: Task; project: Project };

export default function AssignedTaskPage() {
  const assignmentId = useParams<{ assignmentId: string }>().assignmentId;
  const [detail, setDetail] = useState<AssignedTask | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<AssignedTask>(`/annotator/assignments/${assignmentId}/task`)
      .then(setDetail)
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load assigned task."))
      .finally(() => setLoading(false));
  }, [assignmentId]);

  async function start() {
    try {
      const assignment = await apiRequest<Assignment>(`/annotator/assignments/${assignmentId}/start`, { method: "POST" });
      if (detail) setDetail({ ...detail, assignment });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to start assignment.");
    }
  }

  return (
    <DashboardShell title="Assigned task">
      {loading ? <LoadingState /> : null}
      {error ? <ErrorState message={error} /> : null}
      {detail ? <article className="space-y-6"><header><p className="text-sm text-sky-400">{detail.project.name}</p><h2 className="mt-1 text-2xl font-semibold">{detail.task.external_id}</h2><p className="mt-2 text-slate-400">Status: {detail.assignment.status.replaceAll("_", " ")} · Priority: {detail.task.priority}</p></header>{detail.assignment.status === "assigned" || detail.assignment.status === "returned" ? <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950" onClick={start}>Start task</button> : null}<section><h3 className="font-semibold">Source payload</h3><pre className="mt-2 overflow-auto rounded-xl border border-slate-800 bg-slate-900 p-5 text-sm text-slate-300">{JSON.stringify(detail.task.source_payload, null, 2)}</pre></section><section><h3 className="font-semibold">Metadata</h3><pre className="mt-2 overflow-auto rounded-xl border border-slate-800 bg-slate-900 p-5 text-sm text-slate-300">{JSON.stringify(detail.task.metadata, null, 2)}</pre></section><p className="rounded-lg border border-amber-900 bg-amber-950/30 p-4 text-sm text-amber-200">The full evaluation and submission workflow will be added in a later phase.</p></article> : null}
    </DashboardShell>
  );
}
