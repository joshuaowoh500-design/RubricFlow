"use client";

import type { AdminEvaluationDetail, Project } from "@rubricflow/types";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { ReadOnlyEvaluationDetail } from "../../../../components/evaluation-workspace";
import { ErrorState, LoadingState } from "../../../../components/request-state";
import { apiRequest } from "../../../../lib/auth";

export default function AdminEvaluationPage() {
  const evaluationId = useParams<{ evaluationId: string }>().evaluationId;
  const [evaluation, setEvaluation] = useState<AdminEvaluationDetail | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<AdminEvaluationDetail>(`/admin/evaluations/${evaluationId}`)
      .then(async (loadedEvaluation) => {
        setEvaluation(loadedEvaluation);
        setProject(await apiRequest<Project>(`/admin/projects/${loadedEvaluation.project_id}`));
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : "Unable to load this evaluation."),
      );
  }, [evaluationId]);

  return (
    <DashboardShell
      breadcrumbs={project ? [{ label: "Home", href: "/admin" }, { label: "Organizations", href: "/admin/organizations" }, { label: "Organization", href: `/admin/organizations/${project.organization_id}/projects` }, { label: "Project", href: `/admin/projects/${project.id}?section=evaluations` }, { label: evaluation?.task.external_id ?? "Evaluation" }] : [{ label: "Home", href: "/admin" }, { label: "Evaluation" }]}
      context={project ? { organization: { id: project.organization_id }, project: { id: project.id, name: project.name } } : undefined}
      title="Evaluation detail"
    >
      {!evaluation && !error ? <LoadingState /> : null}
      {error ? <ErrorState message={error} /> : null}
      {evaluation ? <ReadOnlyEvaluationDetail evaluation={evaluation} /> : null}
    </DashboardShell>
  );
}
