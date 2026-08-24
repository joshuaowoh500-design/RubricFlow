import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Project, ProjectReadiness } from "@rubricflow/types";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import { ProjectOnboarding } from "./project-onboarding";

vi.mock("../lib/auth", () => ({
  apiRequest: vi.fn(),
}));

const project: Project = {
  id: "project-1",
  organization_id: "organization-1",
  name: "Quality project",
  slug: "quality-project",
  description: null,
  project_type: "text_evaluation",
  status: "draft",
  required_annotations_per_task: 1,
  review_required: true,
  completion_policy: "all_assigned",
  rejected_evaluations_count_as_valid: false,
  created_by_id: "admin-1",
  created_at: "2026-07-24T00:00:00Z",
  updated_at: "2026-07-24T00:00:00Z",
};

const incompleteReadiness: ProjectReadiness = {
  project_id: project.id,
  status: "draft",
  ready_to_activate: false,
  blocking_reasons: [
    "Add at least one active Annotator to the project.",
    "Create a rubric with criteria and publish it.",
  ],
  activation_blocking_reasons: [
    "Add at least one active Annotator to the project.",
    "Create a rubric with criteria and publish it.",
  ],
  allowed_transitions: ["active", "archived"],
  active_annotators: 0,
  active_reviewers: 0,
  published_rubrics: 0,
  task_count: 0,
  assignment_ready_task_count: 0,
  items: [
    {
      key: "settings",
      label: "Configure project settings",
      complete: true,
      required: true,
      detail: "1 annotation(s) required per task; review enabled.",
      action: "settings",
    },
    {
      key: "workforce",
      label: "Create project workforce",
      complete: false,
      required: true,
      detail: "Add at least one active Annotator to the project.",
      action: "workforce",
    },
    {
      key: "rubric",
      label: "Publish a rubric",
      complete: false,
      required: true,
      detail: "Create a rubric with criteria and publish it.",
      action: "rubrics",
    },
  ],
};

describe("Milestone 2 project onboarding", () => {
  beforeEach(() => {
    vi.mocked(apiRequest).mockReset();
  });

  it("shows ordered prerequisites and contextual workforce navigation", () => {
    const onNavigate = vi.fn();
    render(
      <ProjectOnboarding
        onNavigate={onNavigate}
        onProjectChange={vi.fn()}
        onReadinessChange={vi.fn()}
        project={project}
        readiness={incompleteReadiness}
      />,
    );

    expect(screen.getByRole("heading", { name: "Project readiness" })).toBeInTheDocument();
    expect(screen.getByText("Setup required")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Activate project" })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Complete 2 required step(s) before activation.",
    );
    expect(screen.getByRole("link", { name: "Manage workforce" })).toHaveAttribute(
      "href",
      "/admin/workforce?organization_id=organization-1&project_id=project-1",
    );

    fireEvent.click(screen.getByRole("button", { name: "Open rubrics" }));
    expect(onNavigate).toHaveBeenCalledWith("rubrics");
  });

  it("activates only after the backend confirms readiness", async () => {
    const completeReadiness: ProjectReadiness = {
      ...incompleteReadiness,
      ready_to_activate: true,
      blocking_reasons: [],
      activation_blocking_reasons: [],
      active_annotators: 1,
      active_reviewers: 1,
      published_rubrics: 1,
      task_count: 1,
      assignment_ready_task_count: 1,
      items: incompleteReadiness.items.map((item) => ({ ...item, complete: true })),
    };
    const activeProject = { ...project, status: "active" as const };
    const activeReadiness = {
      ...completeReadiness,
      status: "active" as const,
      allowed_transitions: ["paused", "completed", "archived"] as const,
    };
    vi.mocked(apiRequest)
      .mockResolvedValueOnce(activeProject)
      .mockResolvedValueOnce(activeReadiness);
    const onProjectChange = vi.fn();
    const onReadinessChange = vi.fn();
    render(
      <ProjectOnboarding
        onNavigate={vi.fn()}
        onProjectChange={onProjectChange}
        onReadinessChange={onReadinessChange}
        project={project}
        readiness={completeReadiness}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Activate project" }));

    await waitFor(() => {
      expect(apiRequest).toHaveBeenNthCalledWith(
        1,
        "/admin/projects/project-1/status",
        {
          method: "PATCH",
          body: JSON.stringify({ status: "active" }),
        },
      );
    });
    expect(apiRequest).toHaveBeenNthCalledWith(
      2,
      "/admin/projects/project-1/readiness",
    );
    expect(onProjectChange).toHaveBeenCalledWith(activeProject);
    expect(onReadinessChange).toHaveBeenCalledWith(activeReadiness);
  });

  it("keeps activation blocked and exposes backend errors", async () => {
    const ready = {
      ...incompleteReadiness,
      ready_to_activate: true,
      activation_blocking_reasons: [],
    };
    vi.mocked(apiRequest).mockRejectedValueOnce(
      new Error("Project is not ready to activate"),
    );
    render(
      <ProjectOnboarding
        onNavigate={vi.fn()}
        onProjectChange={vi.fn()}
        onReadinessChange={vi.fn()}
        project={project}
        readiness={ready}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Activate project" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Project is not ready to activate",
    );
  });
});
