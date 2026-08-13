"use client";

import type { Project, ReviewDetail } from "@rubricflow/types";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { ErrorState, LoadingState } from "../../../../components/request-state";
import { apiRequest } from "../../../../lib/auth";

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
    {review ? <section className="space-y-4"><div className="rounded-xl border border-slate-800 p-4"><h2 className="text-xl font-semibold">Review cycle</h2><p className="mt-2 text-slate-300">Status {review.status} · {review.decision ?? "no terminal decision"} · {review.assignment_method} assignment</p><p className="text-sm text-slate-400">Assigned {new Date(review.assigned_at).toLocaleString()} · started {review.started_at ? new Date(review.started_at).toLocaleString() : "not started"} · completed {review.completed_at ? new Date(review.completed_at).toLocaleString() : "not completed"}</p></div><div className="rounded-xl border border-slate-800 p-4"><h3 className="font-semibold">Immutable history</h3>{review.history.length ? review.history.map((entry) => <p className="mt-2 text-sm" key={entry.id}>{entry.action} · {entry.previous_status ?? "none"} → {entry.new_status} · {new Date(entry.created_at).toLocaleString()}</p>) : <p className="mt-2 text-sm text-slate-400">No history entries.</p>}</div></section> : null}
  </DashboardShell>;
}
