"use client";

import type { Project, ReviewDetail } from "@rubricflow/types";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { ErrorState, LoadingState } from "../../../../components/request-state";
import { apiRequest } from "../../../../lib/auth";
import { displayLabel, formatDateTime, userIdentity } from "../../../../lib/display";

export default function AdminReviewDetailPage() {
  const reviewId = useParams<{ reviewId: string }>().reviewId;
  const [review, setReview] = useState<ReviewDetail | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<ReviewDetail>(`/admin/reviews/${reviewId}`)
      .then(async (loadedReview) => {
        setReview(loadedReview);
        setProject(await apiRequest<Project>(`/admin/projects/${loadedReview.project_id}`));
      })
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load review detail."));
  }, [reviewId]);

  return <DashboardShell
    breadcrumbs={project ? [{ label: "Home", href: "/admin" }, { label: "Organizations", href: "/admin/organizations" }, { label: "Organization", href: `/admin/organizations/${project.organization_id}/projects` }, { label: "Project", href: `/admin/projects/${project.id}?section=review-recovery` }, { label: review?.evaluation.task.external_id ?? "Review" }] : [{ label: "Home", href: "/admin" }, { label: "Review" }]}
    context={project ? { organization: { id: project.organization_id }, project: { id: project.id, name: project.name } } : undefined}
    title="Review detail"
  >
    {!review && !error ? <LoadingState /> : null}
    {error ? <ErrorState message={error} /> : null}
    {review ? <section className="space-y-4"><div className="rounded-xl border border-slate-800 p-4"><h2 className="text-xl font-semibold">{review.task_external_id} review</h2><p className="mt-2 text-slate-300">{review.project_name} · {displayLabel(review.status)} · {displayLabel(review.decision, "No terminal decision")} · {displayLabel(review.assignment_method)} assignment</p><p className="text-sm text-slate-400">Annotator: {userIdentity(review, { includeUsername: true })} · Reviewer: {userIdentity({ display_name: review.reviewer_display_name, username: review.reviewer_username }, { includeUsername: true })}</p><p className="text-sm text-slate-400">Assigned {formatDateTime(review.assigned_at)} · Started {formatDateTime(review.started_at)} · Completed {formatDateTime(review.completed_at)}</p></div><div className="rounded-xl border border-slate-800 p-4"><h3 className="font-semibold">Immutable history</h3>{review.history.length ? review.history.map((entry) => <p className="mt-2 text-sm" key={entry.id}>{entry.reviewer_display_name} · {displayLabel(entry.action)} · {displayLabel(entry.previous_status, "Unassigned")} → {displayLabel(entry.new_status)} · {formatDateTime(entry.created_at)}</p>) : <p className="mt-2 text-sm text-slate-400">No history entries.</p>}</div></section> : null}
  </DashboardShell>;
}
