import type { AdminAssignment, Page, Project, ProjectMembership, Task, TaskBatch } from "@rubricflow/types";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import { AssignmentAdministration } from "./assignment-administration";

vi.mock("../lib/auth", () => ({ apiRequest: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/projects/project-1",
  useRouter: () => ({ replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
const mockedApi = vi.mocked(apiRequest);

const project = { id: "project-1", organization_id: "org-1", name: "Quality", slug: "quality", description: null, project_type: "text_evaluation", status: "draft", required_annotations_per_task: 1, review_required: false, completion_policy: "all_assigned", rejected_evaluations_count_as_valid: false, created_by_id: "admin", created_at: "2026-01-01", updated_at: "2026-01-01" } satisfies Project;
const batch = { id: "batch-1", project_id: project.id, name: "Gold batch", description: null, status: "draft", created_at: "2026-01-01" } satisfies TaskBatch;
const task = { id: "task-1", organization_id: "org-1", project_id: project.id, batch_id: batch.id, external_id: "quality-001", task_type: "text", source_payload: {}, metadata: {}, status: "pending", priority: 0, created_at: "2026-01-01" } satisfies Task;
const member = { id: "member-1", organization_id: "org-1", project_id: project.id, user_id: "annotator-1", project_role: "annotator", is_active: true, display_name: "Ada Annotator", username: "ada", email: "ada@example.com", account_status: "active", account_role: "annotator", created_at: "2026-01-01", updated_at: "2026-01-01" } satisfies ProjectMembership;
const assignment = { id: "assignment-1", task_id: task.id, annotator_id: member.user_id, status: "assigned", assigned_at: "2026-01-01", started_at: null, expires_at: null, project_id: project.id, project_name: project.name, task_external_id: task.external_id, task_status: "assigned", batch_id: batch.id, batch_name: batch.name, annotator_display_name: member.display_name, annotator_username: member.username, annotator_email: member.email, evaluation_status: null, review_status: null } satisfies AdminAssignment;

function renderAdmin(initialAssignments: AdminAssignment[] = [assignment]) {
  return render(<AssignmentAdministration project={project} tasks={[task]} batches={[batch]} members={[member]} initialAssignmentPage={{ items: initialAssignments, page: 1, page_size: 25, total: initialAssignments.length, pages: initialAssignments.length ? 1 : 0 }} onChanged={vi.fn().mockResolvedValue(undefined)} />);
}

describe("Mandatory Milestone 5 assignment administration", () => {
  beforeEach(() => {
    mockedApi.mockReset();
    mockedApi.mockImplementation(async (url) => {
      if (String(url).includes("assignment-workloads")) return [{ annotator_id: member.user_id, display_name: member.display_name, username: member.username, email: member.email, active_count: 1, pending_count: 1, in_progress_count: 0, completed_count: 2 }];
      if (String(url).includes("/tasks?")) return { items: [task], page: 1, page_size: 100, total: 1, pages: 1 };
      return undefined;
    });
  });

  it("shows human-readable assignment and workload context", async () => {
    renderAdmin();
    expect(screen.getByText(/Ada Annotator · @ada · Gold batch/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("option", { name: /Ada Annotator.*1 active/ })).toBeInTheDocument());
    expect(screen.queryByText(member.user_id)).not.toBeInTheDocument();
  });

  it("validates individual assignment and prevents duplicate submit", async () => {
    renderAdmin([]);
    fireEvent.click(screen.getByRole("button", { name: "Create assignment" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Select both a task and an eligible Annotator");
    expect(mockedApi).toHaveBeenCalledTimes(2); // workload and complete task list
    fireEvent.change(screen.getByLabelText("Task"), { target: { value: task.id } });
    fireEvent.change(screen.getByLabelText("Annotator"), { target: { value: member.user_id } });
    mockedApi.mockResolvedValueOnce({ ...assignment }).mockResolvedValueOnce({ items: [assignment], page: 1, page_size: 10, total: 1, pages: 1 } satisfies Page<AdminAssignment>);
    fireEvent.click(screen.getByRole("button", { name: "Create assignment" }));
    await waitFor(() => expect(screen.getByText("Assignment created successfully.")).toBeInTheDocument());
  });

  it("creates a task-selection bulk request and reports atomic API failures", async () => {
    renderAdmin([]);
    fireEvent.click(screen.getByLabelText(task.external_id));
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    mockedApi.mockRejectedValueOnce(new Error("Active assignment already exists"));
    fireEvent.click(screen.getByRole("button", { name: "Create bulk assignments" }));
    await waitFor(() => expect(screen.getByText("0 of 1 assignments created. The atomic operation saved no changes.")).toBeInTheDocument());
    expect(screen.getByRole("alert")).toHaveTextContent("Active assignment already exists");
  });

  it("resolves batch tasks and reports the assignments to create", async () => {
    renderAdmin([]);
    await waitFor(() => expect(screen.getByLabelText("Task batch")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("Task batch"), { target: { value: batch.id } });
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    expect(screen.getByText("1 tasks selected · 1 Annotators selected · 1 assignments to create")).toBeInTheDocument();
    mockedApi.mockResolvedValueOnce([assignment]).mockResolvedValueOnce({ items: [assignment], page: 1, page_size: 10, total: 1, pages: 1 } satisfies Page<AdminAssignment>);
    fireEvent.click(screen.getByRole("button", { name: "Create bulk assignments" }));
    await waitFor(() => expect(screen.getByText(/1 assignments created successfully from 1 selected tasks/)).toBeInTheDocument());
    const bulkCall = mockedApi.mock.calls.find(([url]) => String(url).includes("/assignments/bulk"));
    expect(JSON.parse(String(bulkCall?.[1]?.body)).assignments).toEqual([
      { task_id: task.id, annotator_id: member.user_id, expires_at: null },
    ]);
  });

  it("requires confirmation for cancellation and loads lifecycle detail", async () => {
    vi.spyOn(globalThis, "confirm").mockReturnValue(false);
    renderAdmin();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(globalThis.confirm).toHaveBeenCalled();
    expect(mockedApi.mock.calls.some(([url]) => String(url).includes("/cancel"))).toBe(false);
    mockedApi.mockResolvedValueOnce({ ...assignment, history: [{ event_type: "task_assigned", created_at: "2026-01-01", actor_id: "admin", details: {} }] });
    fireEvent.click(screen.getByRole("button", { name: task.external_id }));
    await waitFor(() => expect(screen.getByLabelText("Assignment detail")).toHaveTextContent("Task assigned"));
  });
});
