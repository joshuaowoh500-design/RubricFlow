import { render, screen } from "@testing-library/react";
import type { AdminEvaluationSummary, ReviewComment, ReviewHistoryEntry } from "@rubricflow/types";
import { describe, expect, it } from "vitest";

import { EvaluationList } from "./evaluation-list";
import { ReviewHistoryPanel } from "./review-history-panel";

const hiddenBatchId = "10000000-0000-4000-8000-000000000001";
const hiddenCriterionId = "10000000-0000-4000-8000-000000000002";

describe("identity display cleanup", () => {
  it("renders task, person, status, and batch context without transport UUIDs", () => {
    const evaluation: AdminEvaluationSummary = {
      id: "10000000-0000-4000-8000-000000000003",
      task_external_id: "TASK-1042",
      task_id: "10000000-0000-4000-8000-000000000004",
      task_type: "multimodal",
      annotator_id: "10000000-0000-4000-8000-000000000005",
      annotator_display_name: "Ada Annotator",
      annotator_username: "ada",
      status: "submitted",
      completed_at: "2026-08-13T12:30:00Z",
      batch_id: hiddenBatchId,
      batch_name: "August safety batch",
      rubric_version: 3,
      review_status: "in_progress",
    };

    render(<EvaluationList evaluations={[evaluation]} />);

    expect(screen.getByText("TASK-1042 — Multimodal")).toBeInTheDocument();
    expect(screen.getByText("Ada Annotator")).toBeInTheDocument();
    expect(screen.getByText("August safety batch")).toBeInTheDocument();
    expect(screen.getByText("Review: In progress")).toBeInTheDocument();
    expect(screen.queryByText(hiddenBatchId)).not.toBeInTheDocument();
  });

  it("attributes immutable review records without exposing criterion UUIDs", () => {
    const comments: ReviewComment[] = [{
      id: "comment-1",
      author_id: "reviewer-1",
      author_display_name: "Rita Reviewer",
      criterion_id: hiddenCriterionId,
      comment: "Please add concrete evidence.",
      created_at: "2026-08-13T12:30:00Z",
    }];
    const history: ReviewHistoryEntry[] = [{
      id: "history-1",
      reviewer_id: "reviewer-1",
      reviewer_display_name: "Rita Reviewer",
      action: "returned_for_correction",
      previous_status: "in_progress",
      new_status: "completed",
      comments_snapshot: {},
      created_at: "2026-08-13T12:30:00Z",
    }];

    render(<ReviewHistoryPanel comments={comments} history={history} />);

    expect(screen.getAllByText(/Rita Reviewer/)).toHaveLength(2);
    expect(screen.getByText(/Criterion comment/)).toBeInTheDocument();
    expect(screen.getByText(/Returned for correction/)).toBeInTheDocument();
    expect(screen.queryByText(hiddenCriterionId)).not.toBeInTheDocument();
  });
});
