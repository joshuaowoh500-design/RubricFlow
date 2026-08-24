import type { DatasetExport, Page, Project, TaskBatch } from "@rubricflow/types";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import { DatasetExports } from "./dataset-exports";

vi.mock("../lib/auth", () => ({ apiRequest: vi.fn() }));
const mockedApi = vi.mocked(apiRequest);

const project = {
  id: "project-1",
  organization_id: "org-1",
  name: "Export Project",
  slug: "export-project",
  description: null,
  project_type: "text_evaluation",
  status: "active",
  required_annotations_per_task: 1,
  review_required: true,
  completion_policy: "all_assigned",
  rejected_evaluations_count_as_valid: false,
  created_by_id: "admin-1",
  created_at: "2026-08-25T00:00:00Z",
  updated_at: "2026-08-25T00:00:00Z",
} satisfies Project;

const batch = {
  id: "batch-1",
  project_id: project.id,
  name: "Training batch",
  description: null,
  status: "active",
  created_at: "2026-08-25T00:00:00Z",
} satisfies TaskBatch;

const completed = {
  id: "export-1",
  organization_id: project.organization_id,
  project_id: project.id,
  requested_by_user_id: "admin-1",
  requester_display_name: "Olivia Owner",
  status: "completed",
  format: "jsonl",
  schema_version: "1.0",
  filters: {},
  total_records: 4,
  exported_records: 4,
  artifact_size_bytes: 2048,
  checksum_algorithm: "sha256",
  checksum: "abc123456789def123456789def123456789def123456789def123456789abcd",
  created_at: "2026-08-25T01:00:00Z",
  started_at: "2026-08-25T01:00:00Z",
  completed_at: "2026-08-25T01:00:01Z",
  failed_at: null,
  failure_reason: null,
  artifact_available: true,
} satisfies DatasetExport;

function exportPage(items: DatasetExport[] = [completed]): Page<DatasetExport> {
  return { items, page: 1, page_size: 10, total: items.length, pages: items.length ? 1 : 0 };
}

describe("Phase 6 dataset exports", () => {
  beforeEach(() => {
    mockedApi.mockReset();
    mockedApi.mockResolvedValue(exportPage());
  });

  it("renders human-readable immutable export history without artifact paths", async () => {
    render(<DatasetExports batches={[batch]} project={project} />);
    expect(screen.getByText("Loading exports…")).toBeInTheDocument();
    expect(await screen.findByText("Olivia Owner")).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("abc123456789…")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download" })).toHaveAttribute(
      "href",
      expect.stringContaining(`/admin/projects/${project.id}/exports/${completed.id}/download`),
    );
    expect(screen.queryByText(/artifact_content|artifact_filename|\/var\//)).not.toBeInTheDocument();
  });

  it("submits controlled filters and refreshes successful history", async () => {
    mockedApi
      .mockResolvedValueOnce(exportPage([]))
      .mockResolvedValueOnce(completed)
      .mockResolvedValueOnce(exportPage());
    render(<DatasetExports batches={[batch]} project={project} />);
    await screen.findByText("No exports yet");
    fireEvent.change(screen.getByLabelText("Task batch"), { target: { value: batch.id } });
    fireEvent.change(screen.getByLabelText("Task type"), { target: { value: "text" } });
    fireEvent.change(screen.getByLabelText("Final outcome"), {
      target: { value: "approved" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create JSONL export" }));
    await waitFor(() =>
      expect(mockedApi).toHaveBeenCalledWith(
        `/admin/projects/${project.id}/exports`,
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            format: "jsonl",
            filters: {
              batch_id: batch.id,
              task_type: "text",
              final_outcome: "approved",
            },
          }),
        }),
      ),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Export completed with 4 record(s).",
    );
    expect(screen.getByText("Olivia Owner")).toBeInTheDocument();
  });

  it("shows safe failure and refresh behavior", async () => {
    const failed = {
      ...completed,
      id: "export-failed",
      status: "failed",
      exported_records: 0,
      checksum: null,
      checksum_algorithm: null,
      artifact_size_bytes: null,
      completed_at: null,
      failed_at: "2026-08-25T01:00:01Z",
      failure_reason: "Export generation failed",
      artifact_available: false,
    } satisfies DatasetExport;
    mockedApi.mockResolvedValue(exportPage([failed]));
    render(<DatasetExports batches={[]} project={project} />);
    expect(await screen.findByText("Export generation failed")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Download" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(mockedApi).toHaveBeenCalledTimes(2));
  });

  it("loads the next immutable history page", async () => {
    mockedApi
      .mockResolvedValueOnce({ ...exportPage(), page: 1, total: 2, pages: 2 })
      .mockResolvedValueOnce({
        ...exportPage([{ ...completed, id: "export-2", requester_display_name: "Amir Admin" }]),
        page: 2,
        total: 2,
        pages: 2,
      });
    render(<DatasetExports batches={[]} project={project} />);
    expect(await screen.findByText("Page 1 of 2 · 2 total")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Amir Admin")).toBeInTheDocument();
    expect(mockedApi).toHaveBeenLastCalledWith(
      `/admin/projects/${project.id}/exports?page=2&page_size=10`,
    );
  });

  it("shows API errors and disables draft export creation", async () => {
    mockedApi.mockRejectedValueOnce(new Error("Unable to load exports"));
    const { rerender } = render(<DatasetExports batches={[]} project={project} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to load exports");
    rerender(<DatasetExports batches={[]} project={{ ...project, status: "draft" }} />);
    expect(screen.getByRole("button", { name: "Create JSONL export" })).toBeDisabled();
    expect(screen.getByText("Activate the project before exporting.")).toBeInTheDocument();
  });
});
