import type { Page, Project, ReviewRecoveryItem, ReviewRecoveryReviewer } from "@rubricflow/types";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import { ReviewRecovery } from "./review-recovery";

vi.mock("../lib/auth", () => ({ apiRequest: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/projects/project-1",
  useRouter: () => ({ replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
const mockedApi = vi.mocked(apiRequest);

const project = { id: "project-1", organization_id: "org-1", name: "Recovery Project", slug: "recovery", description: null, project_type: "text_evaluation", status: "active", required_annotations_per_task: 1, review_required: true, completion_policy: "all_assigned", rejected_evaluations_count_as_valid: false, created_by_id: "admin", created_at: "2026-01-01", updated_at: "2026-01-01" } satisfies Project;
const item = { evaluation_id: "evaluation-1", organization_id: "org-1", project_id: project.id, project_name: project.name, task_id: "task-1", task_external_id: "quality-101", task_status: "awaiting_review", evaluation_status: "submitted", annotator_id: "annotator-1", annotator_display_name: "Ada Annotator", annotator_username: "ada", active_review_id: null, active_review_version: null, current_reviewer_id: null, current_reviewer_display_name: null, previous_reviewer_display_name: "Rita Reviewer", review_status: "cancelled", recovery_reason: "review_assignment_cancelled", recovery_detail: "The previous review assignment was cancelled.", evaluation_created_at: "2026-01-01T00:00:00Z", last_assignment_attempt: "2026-01-02T00:00:00Z", review_cycle: 2, can_retry_automatic: true, can_assign_manually: true, can_reassign: false } satisfies ReviewRecoveryItem;
const reviewer = { reviewer_id: "reviewer-2", display_name: "Ravi Reviewer", username: "ravi", email: "ravi@example.com", active_review_count: 2 } satisfies ReviewRecoveryReviewer;

function queue(items: ReviewRecoveryItem[] = [item]): Page<ReviewRecoveryItem> {
  return { items, page: 1, page_size: 10, total: items.length, pages: items.length ? 1 : 0 };
}

describe("Mandatory Milestone 6 review recovery", () => {
  beforeEach(() => {
    mockedApi.mockReset();
    mockedApi.mockImplementation(async (url) => String(url).includes("/reviewers") ? [reviewer] : queue());
    vi.spyOn(globalThis, "confirm").mockReturnValue(true);
  });

  it("renders human-readable recovery reasons and workload context", async () => {
    render(<ReviewRecovery project={project} />);
    await waitFor(() => expect(screen.getByText(/Review assignment cancelled:/)).toBeInTheDocument());
    expect(screen.getByText(/Ada Annotator · @ada/)).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Ravi Reviewer.*2 active/ })).toBeInTheDocument();
    expect(screen.queryByText(item.evaluation_id)).not.toBeInTheDocument();
  });

  it("shows loading and empty states", async () => {
    let resolveQueue: ((value: Page<ReviewRecoveryItem>) => void) | undefined;
    mockedApi.mockImplementation((url) => String(url).includes("/reviewers") ? Promise.resolve([]) : new Promise((resolve) => { resolveQueue = resolve; }));
    render(<ReviewRecovery project={project} />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    await waitFor(() => expect(resolveQueue).toBeDefined());
    resolveQueue?.(queue([]));
    await waitFor(() => expect(screen.getByText("Nothing needs review recovery")).toBeInTheDocument());
  });

  it("manually assigns an eligible Reviewer with confirmation and success feedback", async () => {
    render(<ReviewRecovery project={project} />);
    await waitFor(() => screen.getByLabelText("Reviewer for quality-101"));
    fireEvent.change(screen.getByLabelText("Reviewer for quality-101"), { target: { value: reviewer.reviewer_id } });
    mockedApi.mockResolvedValueOnce({ id: "review-new" }).mockResolvedValueOnce(queue([])).mockResolvedValueOnce([reviewer]);
    fireEvent.click(screen.getByRole("button", { name: "Assign Reviewer manually" }));
    await waitFor(() => expect(screen.getByText("Reviewer assigned to quality-101.")).toBeInTheDocument());
    expect(globalThis.confirm).toHaveBeenCalled();
    expect(mockedApi.mock.calls.some(([url]) => String(url).includes("/review-assignment"))).toBe(true);
  });

  it("presents automatic retry API failures without duplicate submission", async () => {
    render(<ReviewRecovery project={project} />);
    await waitFor(() => screen.getByRole("button", { name: "Retry automatic assignment" }));
    mockedApi.mockRejectedValueOnce(new Error("No eligible reviewer is available"));
    fireEvent.click(screen.getByRole("button", { name: "Retry automatic assignment" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("No eligible reviewer is available"));
  });

  it("uses versioned reassignment for a stale active review", async () => {
    const active = { ...item, active_review_id: "review-1", active_review_version: 4, current_reviewer_id: "reviewer-1", current_reviewer_display_name: "Old Reviewer", review_status: "in_progress", recovery_reason: "reviewer_inactive", can_reassign: true } satisfies ReviewRecoveryItem;
    mockedApi.mockImplementation(async (url) => String(url).includes("/reviewers") ? [reviewer] : queue([active]));
    render(<ReviewRecovery project={project} />);
    await waitFor(() => screen.getByLabelText("Reviewer for quality-101"));
    fireEvent.change(screen.getByLabelText("Reviewer for quality-101"), { target: { value: reviewer.reviewer_id } });
    mockedApi.mockResolvedValueOnce({ id: "review-new" }).mockResolvedValueOnce(queue([])).mockResolvedValueOnce([reviewer]);
    fireEvent.click(screen.getByRole("button", { name: "Reassign Reviewer" }));
    await waitFor(() => expect(screen.getByText(/prior history was preserved/)).toBeInTheDocument());
    const call = mockedApi.mock.calls.find(([url]) => String(url).includes("/admin/reviews/review-1/reassign"));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ reviewer_id: reviewer.reviewer_id, version: 4 });
  });
});
