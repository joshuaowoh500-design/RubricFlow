"use client";

import type { ReviewDecision, ReviewDetail } from "@rubricflow/types";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ApiError, apiRequest } from "../lib/auth";
import { displayLabel, formatDateTime, userIdentity } from "../lib/display";
import { ReadOnlyEvaluationDetail } from "./evaluation-workspace";
import { ErrorState, LoadingState } from "./request-state";
import { ReviewActionDialog } from "./review-action-dialog";
import { ReviewCommentEditor, type PendingReviewComment } from "./review-comment-editor";
import { ReviewHistoryPanel } from "./review-history-panel";

export function ReviewDetailView({ reviewId }: { reviewId: string }) {
  const [review, setReview] = useState<ReviewDetail | null>(null);
  const [pendingComments, setPendingComments] = useState<PendingReviewComment[]>([{ criterion_id: null, comment: "" }]);
  const [action, setAction] = useState<ReviewDecision | null>(null);
  const [returnReason, setReturnReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const loaded = await apiRequest<ReviewDetail>(`/reviewer/reviews/${reviewId}`);
    setReview(loaded);
  }, [reviewId]);
  useEffect(() => {
    let active = true;
    apiRequest<ReviewDetail>(`/reviewer/reviews/${reviewId}`)
      .then((loaded) => { if (active) setReview(loaded); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : "Unable to load review."); });
    return () => { active = false; };
  }, [reviewId]);

  async function start() {
    if (!review) return;
    setBusy(true); setError("");
    try { await apiRequest(`/reviewer/reviews/${review.id}/start`, { method: "POST", body: JSON.stringify({ version: review.version }) }); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to start review."); }
    finally { setBusy(false); }
  }
  function validComments() { return pendingComments.filter((comment) => comment.comment.trim()).map((comment) => ({ ...comment, comment: comment.comment.trim() })); }
  async function saveComments() {
    if (!review) return;
    setBusy(true); setError("");
    try {
      const updated = await apiRequest<ReviewDetail>(`/reviewer/reviews/${review.id}/comments`, { method: "POST", body: JSON.stringify({ version: review.version, comments: validComments() }) });
      setReview(updated); setPendingComments([{ criterion_id: null, comment: "" }]);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to save comments."); }
    finally { setBusy(false); }
  }
  async function decide() {
    if (!review || !action) return;
    setBusy(true); setError("");
    try {
      const payload = action === "approved" ? { version: review.version, comments: validComments() } : { version: review.version, reason: returnReason, comments: validComments() };
      const updated = await apiRequest<ReviewDetail>(`/reviewer/reviews/${review.id}/${action === "returned" ? "return" : action === "approved" ? "approve" : "reject"}`, { method: "POST", body: JSON.stringify(payload) });
      setReview(updated); setPendingComments([]); setAction(null); setReturnReason("");
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) {
        try { await load(); } catch { /* Keep the conflict as the actionable error. */ }
        setError("This review changed before your decision was recorded. The latest state is shown.");
      } else {
        setError(cause instanceof Error ? cause.message : "Unable to record decision.");
      }
    }
    finally { setBusy(false); }
  }

  if (!review && !error) return <LoadingState label="Loading evaluation review…" />;
  if (!review) return <ErrorState message={error} />;
  const active = review.status === "assigned" || review.status === "in_progress";
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4"><div><p className="text-sm text-sky-400">{review.project_name} · {review.task_external_id}</p><p className="mt-1">{displayLabel(review.assignment_method)} assignment · {displayLabel(review.decision || review.status)}</p><p className="mt-1 text-sm text-slate-400">Annotator: {userIdentity({ display_name: review.annotator_display_name, username: review.annotator_username }, { includeUsername: true })} · Reviewer: {userIdentity({ display_name: review.reviewer_display_name, username: review.reviewer_username }, { includeUsername: true })}</p><p className="mt-1 text-xs text-slate-500">Submitted {formatDateTime(review.submission_time)} · Assigned {formatDateTime(review.assigned_at)}</p></div>{review.status === "assigned" ? <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50" disabled={busy} onClick={start} type="button">{busy ? "Starting…" : "Start review"}</button> : null}</div>
      {!active ? <p className="rounded-lg border border-emerald-900 bg-emerald-950/30 p-3 text-sm text-emerald-200" role="status">Review decision recorded. <Link className="font-semibold underline" href="/reviewer">Return to the review queue</Link>.</p> : null}
      {error ? <ErrorState message={error} /> : null}
      <ReadOnlyEvaluationDetail
        evaluation={{
          ...review.evaluation,
          project_name: review.project_name,
          annotator_display_name: review.annotator_display_name,
          annotator_username: review.annotator_username,
        }}
      />
      <ReviewCommentEditor comments={pendingComments} criteria={review.evaluation.rubric.criteria} disabled={!active || busy} onChange={setPendingComments} onSave={saveComments} saving={busy} />
      {active ? <div className="flex flex-wrap justify-end gap-3"><button className="rounded-lg border border-amber-700 px-4 py-2 text-amber-200 disabled:opacity-50" disabled={busy} onClick={() => setAction("returned")} type="button">Return for correction</button><button className="rounded-lg border border-rose-700 px-4 py-2 text-rose-200 disabled:opacity-50" disabled={busy} onClick={() => setAction("rejected")} type="button">Reject</button><button className="rounded-lg bg-emerald-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50" disabled={busy} onClick={() => setAction("approved")} type="button">Approve</button></div> : null}
      <ReviewHistoryPanel comments={review.comments} history={review.history} />
      <ReviewActionDialog action={action} busy={busy} onCancel={() => setAction(null)} onConfirm={decide} onReasonChange={setReturnReason} reason={returnReason} />
    </div>
  );
}
