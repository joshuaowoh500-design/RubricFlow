"use client";

import type { Page, Project, ReviewAssignment, ReviewRecoveryItem, ReviewRecoveryReason, ReviewRecoveryReviewer } from "@rubricflow/types";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { apiRequest } from "../lib/auth";
import { displayLabel, formatDateTime, userIdentity } from "../lib/display";
import { EmptyState, ErrorState, LoadingState } from "./request-state";
import { allowedValue, positiveInt, replaceListQuery } from "../lib/list-state";

const reasonLabels: Record<ReviewRecoveryReason, string> = {
  no_eligible_reviewer: "No eligible Reviewer",
  automatic_assignment_failed: "Automatic assignment failed",
  reviewer_inactive: "Reviewer inactive",
  reviewer_membership_removed: "Reviewer membership removed",
  reviewer_ineligible: "Reviewer ineligible",
  review_assignment_cancelled: "Review assignment cancelled",
  stale_review_assignment: "Stale review assignment",
  awaiting_review_without_active_reviewer: "Awaiting review without active Reviewer",
};

const inputClass = "rounded-lg border border-slate-700 bg-slate-950 px-3 py-2";

export function ReviewRecovery({ project }: { project: Project }) {
  const router = useRouter(); const pathname = usePathname(); const queryState = useSearchParams();
  const [items, setItems] = useState<ReviewRecoveryItem[]>([]);
  const [reviewers, setReviewers] = useState<ReviewRecoveryReviewer[]>([]);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [search, setSearch] = useState(queryState.get("recoverySearch") ?? "");
  const [reason, setReason] = useState<string>(() => allowedValue(queryState.get("reason"), ["", ...Object.keys(reasonLabels)], ""));
  const [page, setPage] = useState(() => positiveInt(queryState.get("recoveryPage"), 1));
  const [pages, setPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const queryString = queryState.toString();
  const appliedQueryString = useRef(queryString);

  async function refresh(nextPage = page) {
    setLoading(true);
    try {
      const query = new URLSearchParams({ page: String(nextPage), page_size: "10" });
      if (search.trim()) query.set("search", search.trim());
      if (reason) query.set("reason", reason);
      const [queue, eligible] = await Promise.all([
        apiRequest<Page<ReviewRecoveryItem>>(`/admin/projects/${project.id}/review-recovery?${query}`),
        apiRequest<ReviewRecoveryReviewer[]>(`/admin/projects/${project.id}/review-recovery/reviewers`),
      ]);
      if (queue.pages && nextPage > queue.pages) { setPage(queue.pages); return; }
      if (!queue.pages && nextPage > 1) { setPage(1); return; }
      setItems(queue.items); setPage(queue.page); setPages(Math.max(1, queue.pages)); setReviewers(eligible); setError("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load review recovery."); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    const timer = globalThis.setTimeout(() => void refresh(page), 0);
    return () => globalThis.clearTimeout(timer);
    // refresh is intentionally driven by the persisted list state below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, project.id, reason, search]);
  useEffect(() => { router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), { recoveryPage: page, recoverySearch: search, reason })); }, [page, pathname, reason, router, search]);
  useEffect(() => { if (queryString === appliedQueryString.current) return; appliedQueryString.current = queryString; const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); setPage(positiveInt(current.get("recoveryPage"), 1)); setSearch(current.get("recoverySearch") ?? ""); setReason(allowedValue(current.get("reason"), ["", ...Object.keys(reasonLabels)], "")); }, 0); return () => globalThis.clearTimeout(timer); }, [queryString]);

  async function retryAutomatic(item: ReviewRecoveryItem) {
    if (!globalThis.confirm(`Retry automatic Reviewer assignment for ${item.task_external_id}?`)) return;
    setSubmitting(true);
    try {
      await apiRequest<ReviewAssignment>(`/admin/evaluations/${item.evaluation_id}/review-assignment/auto`, { method: "POST" });
      setResult(`Automatic assignment recovered ${item.task_external_id}.`); setError(""); await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Automatic recovery failed."); }
    finally { setSubmitting(false); }
  }

  async function assign(item: ReviewRecoveryItem) {
    const reviewerId = selected[item.evaluation_id];
    if (!reviewerId) { setError("Select an eligible Reviewer."); return; }
    const reviewer = reviewers.find((candidate) => candidate.reviewer_id === reviewerId);
    if (!globalThis.confirm(`Assign ${reviewer?.display_name ?? "this Reviewer"} to ${item.task_external_id}?`)) return;
    setSubmitting(true);
    try {
      if (item.can_reassign && item.active_review_id && item.active_review_version !== null) {
        await apiRequest<ReviewAssignment>(`/admin/reviews/${item.active_review_id}/reassign`, { method: "POST", body: JSON.stringify({ reviewer_id: reviewerId, version: item.active_review_version }) });
        setResult(`Review reassigned for ${item.task_external_id}; prior history was preserved.`);
      } else {
        await apiRequest<ReviewAssignment>(`/admin/evaluations/${item.evaluation_id}/review-assignment`, { method: "POST", body: JSON.stringify({ reviewer_id: reviewerId }) });
        setResult(`Reviewer assigned to ${item.task_external_id}.`);
      }
      setError(""); await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Manual recovery failed."); }
    finally { setSubmitting(false); }
  }

  return <section className="space-y-6">
    <div><h2 className="text-xl font-semibold">Review recovery</h2><p className="mt-1 text-sm text-slate-400">Recover submitted evaluations that do not have a usable active Reviewer.</p></div>
    <div className="flex flex-wrap gap-3"><input aria-label="Search review recovery" className={inputClass} onChange={(event) => setSearch(event.target.value)} placeholder="Project, task, Annotator, Reviewer" value={search} /><select aria-label="Recovery reason" className={inputClass} onChange={(event) => setReason(event.target.value)} value={reason}><option value="">All recovery reasons</option>{Object.entries(reasonLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select><button className="rounded bg-slate-700 px-3 py-2" disabled={loading || submitting} onClick={() => refresh(1)} type="button">Refresh state</button></div>
    {error ? <ErrorState message={error} /> : null}{result ? <p aria-live="polite" className="rounded-lg bg-emerald-950 p-3 text-emerald-200">{result}</p> : null}
    {loading ? <LoadingState /> : items.length ? <div className="space-y-4">{items.map((item) => <article className="rounded-xl border border-slate-800 p-4" key={item.evaluation_id}><div className="flex flex-wrap justify-between gap-4"><div><h3 className="font-semibold">{item.task_external_id} · {item.project_name}</h3><p className="text-sm text-slate-300">Annotator: {userIdentity(item, { includeUsername: true })}</p><p className="text-sm text-slate-400">Reviewer: {item.current_reviewer_display_name ?? item.previous_reviewer_display_name ?? "Unassigned"} · Review: {displayLabel(item.review_status, "None")} · Cycle {item.review_cycle}</p><p className="text-xs text-slate-500">Evaluation {displayLabel(item.evaluation_status)} · Task {displayLabel(item.task_status)} · created {formatDateTime(item.evaluation_created_at)} · last attempt {formatDateTime(item.last_assignment_attempt, "None")}</p><p className="mt-2 inline-flex rounded bg-amber-950 px-2 py-1 text-sm text-amber-200">{reasonLabels[item.recovery_reason]}: {item.recovery_detail}</p></div><div className="flex min-w-72 flex-col gap-2"><Link className="text-sm text-sky-300 underline" href={`/admin/evaluations/${item.evaluation_id}`}>Open evaluation details</Link>{item.active_review_id ? <Link className="text-sm text-sky-300 underline" href={`/admin/reviews/${item.active_review_id}`}>Open review details</Link> : null}<select aria-label={`Reviewer for ${item.task_external_id}`} className={inputClass} onChange={(event) => setSelected({ ...selected, [item.evaluation_id]: event.target.value })} value={selected[item.evaluation_id] ?? ""}><option value="">Select eligible Reviewer</option>{reviewers.filter((reviewer) => reviewer.reviewer_id !== item.annotator_id && reviewer.reviewer_id !== item.current_reviewer_id).map((reviewer) => <option key={reviewer.reviewer_id} value={reviewer.reviewer_id}>{userIdentity(reviewer, { includeUsername: true })} · {reviewer.active_review_count} active</option>)}</select><button className="rounded bg-indigo-600 px-3 py-2 disabled:opacity-50" disabled={submitting || !item.can_assign_manually || !selected[item.evaluation_id]} onClick={() => assign(item)} type="button">{item.can_reassign ? "Reassign Reviewer" : "Assign Reviewer manually"}</button><button className="rounded bg-sky-600 px-3 py-2 disabled:opacity-50" disabled={submitting || !item.can_retry_automatic} onClick={() => retryAutomatic(item)} type="button">Retry automatic assignment</button></div></div></article>)}</div> : <EmptyState title="Nothing needs review recovery" detail="Every reviewable evaluation has a usable active or terminal review." />}
    <div className="flex justify-between"><button disabled={page <= 1 || loading} onClick={() => refresh(page - 1)} type="button">Previous</button><span>Page {page} of {pages}</span><button disabled={page >= pages || loading} onClick={() => refresh(page + 1)} type="button">Next</button></div>
  </section>;
}
