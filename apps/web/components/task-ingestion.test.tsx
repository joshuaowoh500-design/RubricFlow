import type { Project, ProjectType, Task, TaskType } from "@rubricflow/types";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import { newTaskDraft, projectTaskType, validateTaskDraft } from "../lib/task-ingestion";
import { TaskIngestion } from "./task-ingestion";

vi.mock("../lib/auth", () => ({ apiRequest: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/projects/project-1",
  useRouter: () => ({ replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
const mockedApi = vi.mocked(apiRequest);

const project = (projectType: ProjectType = "text_evaluation", status: Project["status"] = "draft"): Project => ({
  id: "project-1",
  organization_id: "org-1",
  name: "Quality Project",
  slug: "quality-project",
  description: null,
  project_type: projectType,
  status,
  required_annotations_per_task: 1,
  review_required: false,
  completion_policy: "all_assigned",
  rejected_evaluations_count_as_valid: false,
  created_by_id: "admin-1",
  created_at: "2026-07-25T00:00:00Z",
  updated_at: "2026-07-25T00:00:00Z",
});

function task(taskType: TaskType = "text"): Task {
  return {
    id: "task-1",
    organization_id: "org-1",
    project_id: "project-1",
    batch_id: "batch-1",
    external_id: "task-001",
    task_type: taskType,
    source_payload: {
      media: {
        layout: "single",
        items: [{
          id: "primary",
          label: "Primary",
          media_type: "text",
          text: "Evaluate this",
          url: null,
          language: "en",
          role: "source",
          alt_text: null,
          copy_allowed: false,
        }],
      },
    },
    metadata: {},
    status: "pending",
    priority: 0,
    created_at: "2026-07-25T00:00:00Z",
  };
}

function renderIngestion(overrides: { project?: Project; tasks?: Task[] } = {}) {
  const onTasksChanged = vi.fn();
  const onTasksRefresh = vi.fn().mockResolvedValue(undefined);
  const onBatchesChanged = vi.fn();
  const onReadinessChanged = vi.fn().mockResolvedValue(undefined);
  const tasks = overrides.tasks ?? [];
  render(
    <TaskIngestion
      batches={[{
        id: "batch-1",
        project_id: "project-1",
        name: "Import A",
        description: null,
        status: "draft",
        created_at: "2026-07-25T00:00:00Z",
      }]}
      onBatchesChanged={onBatchesChanged}
      onReadinessChanged={onReadinessChanged}
      onTaskPage={vi.fn()}
      onTasksRefresh={onTasksRefresh}
      onTasksChanged={onTasksChanged}
      project={overrides.project ?? project()}
      taskLoading={false}
      taskPage={{ items: tasks, page: 1, page_size: 10, total: tasks.length, pages: tasks.length ? 1 : 0 }}
      tasks={tasks}
    />,
  );
  return { onTasksChanged, onTasksRefresh, onBatchesChanged, onReadinessChanged };
}

function fillTextTask(externalId = "task-001") {
  fireEvent.change(screen.getByLabelText("External ID"), { target: { value: externalId } });
  fireEvent.change(screen.getByLabelText("Media 1 text"), { target: { value: "Evaluate this response" } });
}

describe("Milestone 4 task ingestion", () => {
  beforeEach(() => mockedApi.mockReset());

  it.each([
    ["text_evaluation", "Text"],
    ["image_evaluation", "Image"],
    ["audio_evaluation", "Audio"],
    ["video_evaluation", "Video"],
    ["multimodal_evaluation", "Multimodal"],
    ["translation_evaluation", "Translation"],
    ["preference_evaluation", "Preference Comparison"],
  ] as const)("renders the structured %s task form", (projectType, label) => {
    renderIngestion({ project: project(projectType) });
    expect(screen.getByLabelText("Task type")).toHaveValue(label);
    expect(screen.queryByLabelText(/JSON/)).not.toBeInTheDocument();
    if (["image_evaluation", "audio_evaluation", "video_evaluation"].includes(projectType)) {
      expect(screen.getByLabelText("Media 1 HTTPS URL")).toBeInTheDocument();
    }
    if (projectType === "translation_evaluation" || projectType === "preference_evaluation") {
      expect(screen.getByLabelText("Media 2 text")).toBeInTheDocument();
    }
  });

  it("validates every task configuration without calling the API", () => {
    for (const projectType of Object.keys(projectTaskType) as ProjectType[]) {
      const taskType = projectTaskType[projectType];
      const errors = validateTaskDraft(newTaskDraft(taskType), taskType);
      expect(errors.externalId).toBe("External ID is required.");
      expect(Object.keys(errors).some((key) => key.includes("content"))).toBe(true);
    }
  });

  it("creates an individual task and displays human-readable context", async () => {
    mockedApi.mockResolvedValueOnce(task());
    const callbacks = renderIngestion({ tasks: [task()] });
    fillTextTask("new-task");
    fireEvent.change(screen.getByLabelText("Source name"), { target: { value: "Customer study" } });
    fireEvent.change(screen.getByLabelText("Batch"), { target: { value: "batch-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Create task" }));
    await waitFor(() => expect(mockedApi).toHaveBeenCalled());
    const request = JSON.parse(String(mockedApi.mock.calls[0][1]?.body));
    expect(request.source_payload.media.items[0].text).toBe("Evaluate this response");
    expect(request.source_payload.source.source_name).toBe("Customer study");
    expect(callbacks.onTasksRefresh).toHaveBeenCalled();
    expect(screen.getByText("Quality Project · Import A · Text")).toBeInTheDocument();
  });

  it("shows field-level validation for required fields and insecure media", () => {
    renderIngestion({ project: project("image_evaluation") });
    fireEvent.change(screen.getByLabelText("Media 1 HTTPS URL"), {
      target: { value: "http://media.example.test/image.png" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create task" }));
    expect(screen.getByText("External ID is required.")).toBeInTheDocument();
    expect(screen.getByText("A browser-loadable HTTPS URL is required.")).toBeInTheDocument();
    expect(mockedApi).not.toHaveBeenCalled();
  });

  it("rejects empty and whitespace-only text before calling the API", () => {
    renderIngestion();
    fireEvent.change(screen.getByLabelText("External ID"), { target: { value: "blank-text" } });
    fireEvent.change(screen.getByLabelText("Media 1 text"), { target: { value: "   \n" } });
    fireEvent.click(screen.getByRole("button", { name: "Create task" }));
    expect(screen.getByText("Text content is required.")).toBeInTheDocument();
    expect(mockedApi).not.toHaveBeenCalled();
  });

  it("creates a batch atomically and reports progress", async () => {
    mockedApi.mockResolvedValueOnce({
      batch: {
        id: "batch-2",
        project_id: "project-1",
        name: "Import B",
        description: null,
        status: "draft",
        created_at: "2026-07-25T00:00:00Z",
      },
      tasks: [{ ...task(), id: "task-2", batch_id: "batch-2" }],
    });
    renderIngestion();
    fireEvent.click(screen.getByRole("button", { name: "Task batch" }));
    fireEvent.change(screen.getByLabelText("Batch name"), { target: { value: "Import B" } });
    const taskCard = screen.getByText("Task 1").closest("div")?.parentElement;
    expect(taskCard).not.toBeNull();
    fireEvent.change(within(taskCard!).getByLabelText("External ID"), { target: { value: "batch-task" } });
    fireEvent.change(within(taskCard!).getByLabelText("Media 1 text"), { target: { value: "Batch content" } });
    fireEvent.click(screen.getByRole("button", { name: "Create batch atomically" }));
    await waitFor(() => expect(screen.getByText("1 of 1 tasks created successfully.")).toBeInTheDocument());
    expect(mockedApi.mock.calls[0][0]).toContain("/batches/with-tasks");
  });

  it("reports an atomic batch API failure with zero partial tasks", async () => {
    mockedApi.mockRejectedValueOnce(new Error("Duplicate external ID"));
    renderIngestion();
    fireEvent.click(screen.getByRole("button", { name: "Task batch" }));
    fireEvent.change(screen.getByLabelText("Batch name"), { target: { value: "Import B" } });
    fireEvent.change(screen.getByLabelText("External ID"), { target: { value: "duplicate" } });
    fireEvent.change(screen.getByLabelText("Media 1 text"), { target: { value: "Batch content" } });
    fireEvent.click(screen.getByRole("button", { name: "Create batch atomically" }));
    await waitFor(() => expect(screen.getByText("0 of 1 tasks created. No changes were saved.")).toBeInTheDocument());
    expect(screen.getByRole("alert")).toHaveTextContent("Duplicate external ID");
  });

  it("handles individual API failures and clears the loading state", async () => {
    mockedApi.mockRejectedValueOnce(new Error("Project is no longer writable"));
    renderIngestion();
    fillTextTask();
    fireEvent.click(screen.getByRole("button", { name: "Create task" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Project is no longer writable"));
    expect(screen.getByRole("button", { name: "Create task" })).not.toBeDisabled();
  });

  it.each(["paused", "completed", "archived"] as const)(
    "disables creation for a %s project",
    (status) => {
      renderIngestion({ project: project("text_evaluation", status) });
      expect(screen.getByRole("alert")).toHaveTextContent(`project is ${status}`);
      expect(screen.getByRole("button", { name: "Create task" })).toBeDisabled();
    },
  );

  it("supports pending task editing, cancellation, and removal", async () => {
    mockedApi
      .mockResolvedValueOnce({ ...task(), external_id: "edited-task" })
      .mockResolvedValueOnce({ ...task(), status: "cancelled" })
      .mockResolvedValueOnce(undefined)
      .mockResolvedValue(undefined);
    renderIngestion({ tasks: [task()] });
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const editForm = screen.getByRole("button", { name: "Save task" }).closest("form")!;
    fireEvent.change(within(editForm).getByLabelText("External ID"), { target: { value: "edited-task" } });
    fireEvent.click(within(editForm).getByRole("button", { name: "Save task" }));
    await waitFor(() => expect(mockedApi.mock.calls[0][1]?.method).toBe("PUT"));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(mockedApi.mock.calls[1][0]).toContain("/cancel"));
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(mockedApi.mock.calls[2][1]?.method).toBe("DELETE"));
  });
});
