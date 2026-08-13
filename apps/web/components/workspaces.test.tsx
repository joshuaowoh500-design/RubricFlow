import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CriterionManager } from "./criterion-manager";
import { OrganizationSelector } from "./organization-selector";
import { ProjectForm } from "./project-form";
import { ProjectList } from "./project-list";
import { EmptyState, PermissionDenied } from "./request-state";
import { TaskQueue } from "./task-queue";

describe("Phase Three workspace components", () => {
  it("selects an organization", () => {
    const onChange = vi.fn();
    render(
      <OrganizationSelector
        organizations={[{ id: "org-1", name: "Acme", slug: "acme", is_active: true, created_at: "2026-07-21", updated_at: "2026-07-21", created_by_id: "admin-1" }]}
        value=""
        onChange={onChange}
      />,
    );
    fireEvent.change(screen.getByLabelText("Organization"), { target: { value: "org-1" } });
    expect(onChange).toHaveBeenCalledWith("org-1");
  });

  it("validates project creation before calling the API", () => {
    render(<ProjectForm organizationId="org-1" onCreated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Project name"), { target: { value: "A" } });
    fireEvent.change(screen.getByLabelText("Project slug"), { target: { value: "Not Valid" } });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect(screen.getByRole("alert")).toHaveTextContent("lowercase hyphenated slug");
  });

  it("renders the project list", () => {
    render(
      <ProjectList projects={[{ id: "project-1", organization_id: "org-1", name: "Search Quality", slug: "search-quality", description: null, project_type: "search_quality", status: "active", required_annotations_per_task: 1, review_required: true, completion_policy: "all_assigned", rejected_evaluations_count_as_valid: false, created_by_id: "admin-1", created_at: "2026-07-21", updated_at: "2026-07-21" }]} />,
    );
    expect(screen.getByText("Search Quality")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
  });

  it("renders and validates rubric criterion management", () => {
    render(
      <CriterionManager
        projectId="project-1"
        rubricId="rubric-1"
        initialCriteria={[{ id: "criterion-1", rubric_id: "rubric-1", name: "Accuracy", description: null, display_order: 0, criterion_type: "numeric_score", is_required: true, minimum_score: 1, maximum_score: 5, allowed_options: null, configuration: { helper_text: null, render_as: null, comment_required_options: [], exclusive_options: [], is_final_rationale: false, max_length: 10000, max_selected: null } }]}
      />,
    );
    expect(screen.getByText("Accuracy")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add criterion" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Criterion title is required");
  });

  it("renders the annotator task queue", () => {
    render(
      <TaskQueue assignments={[{ id: "assignment-1", task_id: "task-1", annotator_id: "worker-1", status: "assigned", assigned_at: "2026-07-21T00:00:00Z", started_at: null, expires_at: null, project_id: "project-1", project_name: "Safety Eval", external_id: "sample-42", priority: 9 }]} />,
    );
    expect(screen.getByText("Safety Eval")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "sample-42" })).toHaveAttribute("href", "/annotator/assignments/assignment-1");
  });

  it("renders permission and empty states", () => {
    const { rerender } = render(<PermissionDenied />);
    expect(screen.getByRole("alert")).toHaveTextContent("do not have permission");
    rerender(<EmptyState title="No projects" detail="Create the first project." />);
    expect(screen.getByText("No projects")).toBeInTheDocument();
  });
});
