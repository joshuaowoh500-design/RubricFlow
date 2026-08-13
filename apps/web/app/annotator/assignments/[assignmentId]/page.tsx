"use client";

import type { Evaluation, EvaluationNavigation } from "@rubricflow/types";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { EvaluationWorkspace } from "../../../../components/evaluation-workspace";
import { ErrorState, LoadingState } from "../../../../components/request-state";
import { apiRequest } from "../../../../lib/auth";

export default function AssignedTaskPage() {
  const assignmentId = useParams<{ assignmentId: string }>().assignmentId;
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [navigation, setNavigation] = useState<EvaluationNavigation | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      apiRequest<Evaluation>(`/annotator/assignments/${assignmentId}/evaluation`, {
        method: "POST",
      }),
      apiRequest<EvaluationNavigation>(`/annotator/assignments/${assignmentId}/navigation`),
    ])
      .then(([loadedEvaluation, loadedNavigation]) => {
        setEvaluation(loadedEvaluation);
        setNavigation(loadedNavigation);
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : "Unable to start this evaluation."),
      )
      .finally(() => setLoading(false));
  }, [assignmentId]);

  return (
    <DashboardShell
      breadcrumbs={[{ label: "Task queue", href: "/annotator" }, { label: evaluation?.task.external_id ?? "Current task" }]}
      title={evaluation?.task.external_id ?? "Evaluation workspace"}
    >
      {loading ? <LoadingState /> : null}
      {error ? <ErrorState message={error} /> : null}
      {evaluation ? <EvaluationWorkspace initialEvaluation={evaluation} navigation={navigation} /> : null}
    </DashboardShell>
  );
}
