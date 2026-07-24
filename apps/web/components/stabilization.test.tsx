import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Project, Rubric } from "@rubricflow/types";
import { describe, expect, it, vi } from "vitest";

import { ProjectCompletionSettings } from "./project-completion-settings";
import { RubricLifecycleControls } from "./rubric-lifecycle-controls";
import { TaskStatusBadge } from "./task-status-badge";

const baseRubric: Rubric = {
  id: "rubric-1",
  organization_id: "org-1",
  project_id: "project-1",
  name: "Quality rubric",
  description: null,
  instructions: {
    title: null,
    formatted_text: null,
    rejection_guidance: null,
    playback_notes: null,
    rejection_reasons: [],
  },
  version: 2,
  status: "draft",
  created_by_id: "admin-1",
  created_at: "2026-07-22T00:00:00Z",
  updated_at: "2026-07-22T00:00:00Z",
};

const project: Project = {
  id: "project-1",
  organization_id: "org-1",
  name: "Quality project",
  slug: "quality-project",
  description: null,
  project_type: "text_evaluation",
  status: "active",
  required_annotations_per_task: 2,
  review_required: true,
  completion_policy: "minimum_required",
  rejected_evaluations_count_as_valid: false,
  created_by_id: "admin-1",
  created_at: "2026-07-22T00:00:00Z",
  updated_at: "2026-07-22T00:00:00Z",
};

function lifecycle(status: Rubric["status"] = "draft", overrides: Partial<{
  onPublish: () => Promise<void>;
  onArchive: () => Promise<void>;
  onCreateVersion: () => Promise<void>;
}> = {}) {
  const handlers = {
    onPublish: vi.fn().mockResolvedValue(undefined),
    onArchive: vi.fn().mockResolvedValue(undefined),
    onCreateVersion: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  render(<RubricLifecycleControls rubric={{ ...baseRubric, status }} {...handlers} />);
  return handlers;
}

describe("Phase 4.5 stabilization controls", () => {
  it("shows rubric status, version, and draft editability", () => {
    lifecycle();
    expect(screen.getByText("Quality rubric · v2")).toBeInTheDocument();
    expect(screen.getByText("draft")).toBeInTheDocument();
    expect(screen.getByText("Editing allowed: Yes")).toBeInTheDocument();
  });

  it("publishes a draft rubric", async () => {
    const { onPublish } = lifecycle();
    fireEvent.click(screen.getByRole("button", { name: "Publish draft" }));
    await waitFor(() => expect(onPublish).toHaveBeenCalledOnce());
  });

  it("archives a published rubric", async () => {
    const { onArchive } = lifecycle("published");
    fireEvent.click(screen.getByRole("button", { name: "Archive rubric" }));
    await waitFor(() => expect(onArchive).toHaveBeenCalledOnce());
  });

  it("creates a new rubric version", async () => {
    const { onCreateVersion } = lifecycle("published");
    fireEvent.click(screen.getByRole("button", { name: "Create new version" }));
    await waitFor(() => expect(onCreateVersion).toHaveBeenCalledOnce());
  });

  it("disables lifecycle actions and shows which action is pending", async () => {
    let resolvePublish: () => void = () => undefined;
    const onPublish = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolvePublish = resolve;
        }),
    );
    lifecycle("draft", { onPublish });

    fireEvent.click(screen.getByRole("button", { name: "Publish draft" }));

    expect(await screen.findByRole("button", { name: "Publishing…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Create new version" })).toBeDisabled();
    resolvePublish();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Publish draft" })).toBeEnabled();
    });
  });

  it("shows lifecycle API errors", async () => {
    lifecycle("published", {
      onArchive: vi.fn().mockRejectedValue(new Error("A published replacement is required.")),
    });

    fireEvent.click(screen.getByRole("button", { name: "Archive rubric" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A published replacement is required.",
    );
  });

  it("marks published rubric editing as unavailable", () => {
    lifecycle("published");
    expect(screen.getByText("Editing allowed: No")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publish draft" })).not.toBeInTheDocument();
  });

  it("submits project completion settings", async () => {
    const onSave = vi.fn().mockResolvedValue({ ...project, review_required: false });
    render(<ProjectCompletionSettings project={project} onSave={onSave} onChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Required annotations per task"), {
      target: { value: "3" },
    });
    fireEvent.change(screen.getByLabelText("Completion policy"), {
      target: { value: "first_valid_submission" },
    });
    fireEvent.click(screen.getByLabelText("Review required"));
    fireEvent.click(screen.getByRole("button", { name: "Save completion settings" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
      required_annotations_per_task: 3,
      review_required: false,
      completion_policy: "first_valid_submission",
    })));
  });

  it("validates the required annotation count", () => {
    const onSave = vi.fn();
    render(<ProjectCompletionSettings project={project} onSave={onSave} onChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Required annotations per task"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save completion settings" }));
    expect(screen.getByRole("alert")).toHaveTextContent("at least 1");
    expect(onSave).not.toHaveBeenCalled();
  });

  it("disables project settings while a save is in flight", async () => {
    let resolveSave: (value: Project) => void = () => undefined;
    const onSave = vi.fn(() => new Promise<Project>((resolve) => {
      resolveSave = resolve;
    }));
    render(<ProjectCompletionSettings project={project} onSave={onSave} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Save completion settings" }));
    expect(await screen.findByRole("button", { name: "Saving settings…" })).toBeDisabled();
    expect(screen.getByLabelText("Completion policy")).toBeDisabled();
    resolveSave(project);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Save completion settings" })).toBeEnabled();
    });
  });

  it("locks settings for terminal projects", () => {
    render(
      <ProjectCompletionSettings
        disabled
        onChange={vi.fn()}
        onSave={vi.fn()}
        project={{ ...project, status: "completed" }}
      />,
    );
    expect(screen.getByRole("button", { name: "Settings locked" })).toBeDisabled();
    expect(screen.getByLabelText("Completion policy")).toBeDisabled();
  });

  it("renders the awaiting-review task status", () => {
    render(<TaskStatusBadge status="awaiting_review" />);
    expect(screen.getByText("awaiting review")).toBeInTheDocument();
  });
});
