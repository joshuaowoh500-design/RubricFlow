"use client";

import type {
  DatasetExport,
  ExportFilters,
  Page,
  Project,
  TaskBatch,
  TaskType,
} from "@rubricflow/types";
import { FormEvent, useEffect, useState } from "react";

import { apiRequest } from "../lib/auth";
import { displayLabel, formatDateTime } from "../lib/display";
import { PaginationControls } from "./pagination-controls";
import { EmptyState, ErrorState, LoadingState } from "./request-state";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TASK_TYPES: TaskType[] = [
  "text",
  "image",
  "audio",
  "video",
  "multimodal",
  "translation",
  "preference_comparison",
];

export function DatasetExports({
  project,
  batches,
}: {
  project: Project;
  batches: TaskBatch[];
}) {
  const [data, setData] = useState<Page<DatasetExport>>({
    items: [],
    page: 1,
    page_size: 10,
    total: 0,
    pages: 0,
  });
  const [filters, setFilters] = useState<ExportFilters>({});
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function load(page = data.page) {
    setLoading(true);
    setError("");
    try {
      const loaded = await apiRequest<Page<DatasetExport>>(
        `/admin/projects/${project.id}/exports?page=${page}&page_size=10`,
      );
      if (loaded.pages && page > loaded.pages) return load(loaded.pages);
      if (!loaded.pages && page > 1) return load(1);
      setData(loaded);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load dataset exports.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load(1);
    // Load once for this project; subsequent updates are explicit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id]);

  async function create(event: FormEvent) {
    event.preventDefault();
    setCreating(true);
    setError("");
    setMessage("");
    try {
      const normalized = Object.fromEntries(
        Object.entries(filters).filter(([, value]) => Boolean(value)),
      );
      const created = await apiRequest<DatasetExport>(
        `/admin/projects/${project.id}/exports`,
        {
          method: "POST",
          body: JSON.stringify({ format: "jsonl", filters: normalized }),
        },
      );
      setMessage(`Export completed with ${created.exported_records} record(s).`);
      await load(1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to create dataset export.");
    } finally {
      setCreating(false);
    }
  }

  return (
    <section className="space-y-6" aria-labelledby="dataset-exports-title">
      <div>
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-400">
          Dataset delivery
        </p>
        <h2 className="mt-2 text-xl font-semibold" id="dataset-exports-title">
          Exports
        </h2>
        <p className="mt-2 max-w-3xl text-sm text-slate-400">
          JSONL exports include only eligible canonical completed outcomes. Worker identities are
          pseudonymous, and completed artifacts remain immutable.
        </p>
      </div>

      <form
        className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-5 md:grid-cols-2 xl:grid-cols-5"
        onSubmit={(event) => void create(event)}
      >
        <label className="grid gap-1 text-sm">
          <span>Task batch</span>
          <select
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              setFilters((current) => ({ ...current, batch_id: event.target.value || undefined }))
            }
            value={filters.batch_id ?? ""}
          >
            <option value="">All batches</option>
            {batches.map((batch) => (
              <option key={batch.id} value={batch.id}>{batch.name}</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-sm">
          <span>Task type</span>
          <select
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                task_type: (event.target.value as TaskType) || undefined,
              }))
            }
            value={filters.task_type ?? ""}
          >
            <option value="">All task types</option>
            {TASK_TYPES.map((taskType) => (
              <option key={taskType} value={taskType}>{displayLabel(taskType)}</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-sm">
          <span>Final outcome</span>
          <select
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                final_outcome: event.target.value as ExportFilters["final_outcome"] || undefined,
              }))
            }
            value={filters.final_outcome ?? ""}
          >
            <option value="">All eligible outcomes</option>
            {project.review_required ? (
              <>
                <option value="approved">Approved</option>
                {project.rejected_evaluations_count_as_valid ? (
                  <option value="rejected">Rejected</option>
                ) : null}
              </>
            ) : (
              <option value="submitted">Submitted</option>
            )}
          </select>
        </label>
        <label className="grid gap-1 text-sm">
          <span>Submitted from</span>
          <input
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                submitted_from: event.target.value
                  ? new Date(event.target.value).toISOString()
                  : undefined,
              }))
            }
            type="datetime-local"
          />
        </label>
        <label className="grid gap-1 text-sm">
          <span>Submitted to</span>
          <input
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                submitted_to: event.target.value
                  ? new Date(event.target.value).toISOString()
                  : undefined,
              }))
            }
            type="datetime-local"
          />
        </label>
        <div className="flex flex-wrap gap-2 md:col-span-2 xl:col-span-5">
          <button
            className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
            disabled={creating || project.status === "draft"}
            type="submit"
          >
            {creating ? "Creating export…" : "Create JSONL export"}
          </button>
          <button
            className="rounded-lg border border-slate-700 px-4 py-2 font-semibold"
            disabled={loading}
            onClick={() => void load()}
            type="button"
          >
            Refresh
          </button>
          {project.status === "draft" ? (
            <p className="self-center text-sm text-amber-300">Activate the project before exporting.</p>
          ) : null}
        </div>
      </form>

      {message ? <p className="text-sm text-emerald-300" role="status">{message}</p> : null}
      {error ? <ErrorState message={error} /> : null}
      {loading && !data.items.length ? <LoadingState label="Loading exports…" /> : null}
      {!loading && !data.items.length ? (
        <EmptyState title="No exports yet" detail="Create an export when this project has an eligible canonical result." />
      ) : null}
      {data.items.length ? (
        <div className="overflow-x-auto rounded-xl border border-slate-800">
          <table className="min-w-full divide-y divide-slate-800 text-left text-sm">
            <thead className="bg-slate-900 text-slate-300">
              <tr>
                {[
                  "Created",
                  "Completed",
                  "Requester",
                  "Status",
                  "Format",
                  "Records",
                  "Schema",
                  "Checksum",
                  "Artifact",
                ].map((heading) => <th className="px-4 py-3" key={heading}>{heading}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {data.items.map((item) => (
                <tr key={item.id}>
                  <td className="px-4 py-3">{formatDateTime(item.created_at)}</td>
                  <td className="px-4 py-3">
                    {item.completed_at ? formatDateTime(item.completed_at) : "Not completed"}
                  </td>
                  <td className="px-4 py-3">{item.requester_display_name}</td>
                  <td className="px-4 py-3">{displayLabel(item.status)}</td>
                  <td className="px-4 py-3 uppercase">{item.format}</td>
                  <td className="px-4 py-3">{item.exported_records}</td>
                  <td className="px-4 py-3">{item.schema_version}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {item.checksum ? `${item.checksum.slice(0, 12)}…` : "Not available"}
                  </td>
                  <td className="px-4 py-3">
                    {item.artifact_available ? (
                      <a
                        className="font-semibold text-sky-300 hover:text-sky-200"
                        href={`${API_URL}/admin/projects/${project.id}/exports/${item.id}/download`}
                      >
                        Download
                      </a>
                    ) : item.status === "failed" ? (
                      <span className="text-red-300">{item.failure_reason || "Export failed"}</span>
                    ) : (
                      <span className="text-slate-500">Not ready</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <PaginationControls
        loading={loading}
        onPage={(page) => void load(page)}
        page={data.page}
        pages={data.pages}
        total={data.total}
      />
    </section>
  );
}
