import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReviewDetail, ReviewQueueItem } from "@rubricflow/types";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ReviewActionDialog } from "./review-action-dialog";
import { ReviewCommentEditor } from "./review-comment-editor";
import { ReviewDetailView } from "./review-detail";
import { ReviewQueue } from "./review-queue";
import { ReadOnlyEvaluationDetail } from "./evaluation-workspace";

const ids = {
  review: "10000000-0000-4000-8000-000000000001",
  evaluation: "10000000-0000-4000-8000-000000000002",
  organization: "10000000-0000-4000-8000-000000000003",
  project: "10000000-0000-4000-8000-000000000004",
  task: "10000000-0000-4000-8000-000000000005",
  assignment: "10000000-0000-4000-8000-000000000006",
  annotator: "10000000-0000-4000-8000-000000000007",
  reviewer: "10000000-0000-4000-8000-000000000008",
  rubric: "10000000-0000-4000-8000-000000000009",
  criterion: "10000000-0000-4000-8000-000000000010",
};

function reviewDetail(status: "assigned" | "completed" = "assigned"): ReviewDetail {
  return {
    id: ids.review,
    organization_id: ids.organization,
    project_id: ids.project,
    task_id: ids.task,
    evaluation_id: ids.evaluation,
    annotator_id: ids.annotator,
    reviewer_id: ids.reviewer,
    assigned_by_id: null,
    assignment_method: "automatic",
    status,
    decision: status === "completed" ? "approved" : null,
    version: status === "completed" ? 1 : 0,
    assigned_at: "2026-07-22T00:00:00Z",
    submission_time: "2026-07-22T00:05:00Z",
    started_at: null,
    completed_at: status === "completed" ? "2026-07-22T00:10:00Z" : null,
    project_name: "Safety",
    task_external_id: "review-001",
    annotator_display_name: "Ada Annotator",
    annotator_username: "ada",
    reviewer_display_name: "Rita Reviewer",
    reviewer_username: "rita",
    evaluation: {
      id: ids.evaluation,
      organization_id: ids.organization,
      project_id: ids.project,
      task_id: ids.task,
      assignment_id: ids.assignment,
      annotator_id: ids.annotator,
      rubric_id: ids.rubric,
      rubric_version: 1,
      snapshot_schema_version: 1,
      status: "submitted",
      version: 2,
      started_at: "2026-07-22T00:00:00Z",
      last_saved_at: null,
      submitted_at: "2026-07-22T00:05:00Z",
      rejected_at: null,
      created_at: "2026-07-22T00:00:00Z",
      updated_at: "2026-07-22T00:05:00Z",
      task: { id: ids.task, external_id: "review-001", task_type: "text", batch_id: null, source_payload: { prompt: "Review this" }, metadata: {} },
      media: { layout: "single", items: [{ id: "task", label: "Task content", media_type: "text", url: null, text: "Review this", language: null, role: "source", alt_text: null, copy_allowed: false }] },
      rubric: { id: ids.rubric, name: "Quality rubric", description: null, version: 1, instructions: { title: null, formatted_text: null, rejection_guidance: null, playback_notes: null, rejection_reasons: [] }, criteria: [{ id: ids.criterion, name: "Rationale", description: null, display_order: 0, criterion_type: "text", is_required: true, minimum_score: null, maximum_score: null, allowed_options: null, configuration: { helper_text: null, render_as: null, comment_required_options: [], exclusive_options: [], is_final_rationale: true, max_length: 10000, max_selected: null } }] },
      responses: [{ id: "10000000-0000-4000-8000-000000000011", criterion_id: ids.criterion, criterion_snapshot: {} as never, response_type: "text", numeric_value: null, boolean_value: null, text_value: "A sound rationale", selected_options: null, created_at: "2026-07-22T00:01:00Z", updated_at: "2026-07-22T00:01:00Z" }],
      rejection: null,
    },
    comments: status === "completed" ? [{ id: "10000000-0000-4000-8000-000000000012", author_id: ids.reviewer, author_display_name: "Rita Reviewer", criterion_id: null, comment: "Approved as submitted", created_at: "2026-07-22T00:10:00Z" }] : [],
    history: [{ id: "10000000-0000-4000-8000-000000000013", reviewer_id: ids.reviewer, reviewer_display_name: "Rita Reviewer", action: status === "completed" ? "approved" : "assigned", previous_status: null, new_status: status === "completed" ? "completed" : "assigned", comments_snapshot: {}, created_at: "2026-07-22T00:00:00Z" }],
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("reviewer workflow", () => {
  it("shows queue context reviewers need to prioritize work", () => {
    const item: ReviewQueueItem = { ...reviewDetail(), priority: 9, project_name: "Safety", rubric_name: "Safety rubric", rubric_version: 1, task_external_id: "safety-42", annotator_username: "worker-1", submission_time: "2026-07-22T00:05:00Z" };
    render(<ReviewQueue reviews={[item]} />);
    expect(screen.getByRole("link", { name: "safety-42" })).toHaveAttribute("href", `/reviewer/reviews/${ids.review}`);
    expect(screen.getByText("Safety")).toBeInTheDocument();
    expect(screen.getByText("Ada Annotator · @worker-1")).toBeInTheDocument();
  });

  it("supports overall and criterion-specific comment drafts", () => {
    const onChange = vi.fn();
    render(<ReviewCommentEditor comments={[{ criterion_id: null, comment: "Overall note" }]} criteria={reviewDetail().evaluation.rubric.criteria} disabled={false} onChange={onChange} onSave={vi.fn()} saving={false} />);
    fireEvent.change(screen.getByLabelText("Comment 1 criterion"), { target: { value: ids.criterion } });
    expect(onChange).toHaveBeenCalledWith([{ criterion_id: ids.criterion, comment: "Overall note" }]);
    expect(screen.getByRole("button", { name: "Save comments" })).toBeEnabled();
  });

  it("requires a reason before confirming a return", () => {
    const confirm = vi.fn();
    render(<ReviewActionDialog action="returned" busy={false} onCancel={vi.fn()} onConfirm={confirm} onReasonChange={vi.fn()} reason="" />);
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
    expect(screen.getByLabelText("Return reason")).toBeInTheDocument();
  });

  it("requires a reason before confirming a rejection", () => {
    render(<ReviewActionDialog action="rejected" busy={false} onCancel={vi.fn()} onConfirm={vi.fn()} onReasonChange={vi.fn()} reason="" />);
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
    expect(screen.getByLabelText("Rejection reason")).toBeInTheDocument();
  });

  it("records an approval and renders the immutable result", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(reviewDetail()), { status: 200, headers: { "Content-Type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify(reviewDetail("completed")), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ReviewDetailView reviewId={ids.review} />);
    await screen.findByRole("button", { name: "Approve" });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText("Approved as submitted")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(fetchMock.mock.calls[1][0]).toContain(`/reviewer/reviews/${ids.review}/approve`);
  });

  it("refreshes stale review state after a decision conflict", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(reviewDetail()), { status: 200, headers: { "Content-Type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Review version conflict" }), { status: 409, headers: { "Content-Type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify(reviewDetail("completed")), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ReviewDetailView reviewId={ids.review} />);
    await screen.findByRole("button", { name: "Approve" });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await screen.findByText("This review changed before your decision was recorded. The latest state is shown.");
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("renders returned reviewer feedback with the evaluation snapshot", () => {
    const detail = reviewDetail();
    detail.evaluation.review_feedback = [{ id: "10000000-0000-4000-8000-000000000014", criterion_id: ids.criterion, comment: "Add concrete evidence.", created_at: "2026-07-22T00:06:00Z" }];
    render(<ReadOnlyEvaluationDetail evaluation={detail.evaluation} />);
    const feedback = screen.getByRole("region", { name: "Reviewer feedback" });
    expect(feedback).toHaveTextContent("Add concrete evidence.");
    expect(feedback).toHaveTextContent("Rationale");
  });
});
