"use client";

import type { AdminEvaluationDetail } from "@rubricflow/types";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { ReadOnlyEvaluationDetail } from "../../../../components/evaluation-workspace";
import { ErrorState, LoadingState } from "../../../../components/request-state";
import { apiRequest } from "../../../../lib/auth";

export default function AdminEvaluationPage() {
  const evaluationId = useParams<{ evaluationId: string }>().evaluationId;
  const [evaluation, setEvaluation] = useState<AdminEvaluationDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<AdminEvaluationDetail>(`/admin/evaluations/${evaluationId}`)
      .then(setEvaluation)
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : "Unable to load this evaluation."),
      );
  }, [evaluationId]);

  return (
    <DashboardShell title="Evaluation detail">
      {!evaluation && !error ? <LoadingState /> : null}
      {error ? <ErrorState message={error} /> : null}
      {evaluation ? <ReadOnlyEvaluationDetail evaluation={evaluation} /> : null}
    </DashboardShell>
  );
}
