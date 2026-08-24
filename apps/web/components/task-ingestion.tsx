"use client";

import type { MediaItem, Page, Project, Task, TaskBatch, TaskStatus, TaskType } from "@rubricflow/types";
import { FormEvent, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { apiRequest } from "../lib/auth";
import { displayLabel } from "../lib/display";
import { allowedValue, positiveInt, replaceListQuery, uuidValue } from "../lib/list-state";
import {
  draftFromTask,
  newTaskDraft,
  projectTaskType,
  taskPayload,
  type TaskDraft,
  type TaskDraftErrors,
  validateTaskDraft,
} from "../lib/task-ingestion";
import { EmptyState, ErrorState } from "./request-state";
import { TaskStatusBadge } from "./task-status-badge";
import { PaginationControls } from "./pagination-controls";

type Props = {
  project: Project;
  batches: TaskBatch[];
  tasks: Task[];
  taskPage: Page<Task>;
  taskLoading: boolean;
  onTaskPage: (page: number, filters?: TaskListFilters) => void;
  onTasksRefresh: (filters?: TaskListFilters) => Promise<void>;
  onBatchesChanged: (batches: TaskBatch[]) => void;
  onTasksChanged: (tasks: Task[]) => void;
  onReadinessChanged: () => Promise<unknown>;
};

export type TaskListFilters = {
  search: string;
  status: string;
  batchId: string;
  taskType: string;
};

export function TaskIngestion({
  project,
  batches,
  tasks,
  taskPage,
  taskLoading,
  onTaskPage,
  onTasksRefresh,
  onBatchesChanged,
  onTasksChanged,
  onReadinessChanged,
}: Props) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const taskType = projectTaskType[project.project_type];
  const [mode, setMode] = useState<"individual" | "batch">("individual");
  const [draft, setDraft] = useState(() => newTaskDraft(taskType));
  const [batchName, setBatchName] = useState("");
  const [batchDescription, setBatchDescription] = useState("");
  const [batchDrafts, setBatchDrafts] = useState<TaskDraft[]>([newTaskDraft(taskType)]);
  const [errors, setErrors] = useState<TaskDraftErrors>({});
  const [requestError, setRequestError] = useState("");
  const [progress, setProgress] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [editingId, setEditingId] = useState("");
  const [editingDraft, setEditingDraft] = useState<TaskDraft | null>(null);
  const [listSearch, setListSearch] = useState(() => searchParams.get("taskSearch") ?? "");
  const [listStatus, setListStatus] = useState<string>(() => allowedValue(searchParams.get("taskStatus"), ["", "pending", "assigned", "in_progress", "awaiting_review", "completed", "cancelled"] as const, ""));
  const [listBatchId, setListBatchId] = useState(() => uuidValue(searchParams.get("taskBatch")));
  const [listTaskType, setListTaskType] = useState<string>(() => allowedValue(searchParams.get("taskType"), ["", taskType] as const, ""));
  const queryString = searchParams.toString();

  const listFilters = { search: listSearch, status: listStatus, batchId: listBatchId, taskType: listTaskType };

  useEffect(() => {
    router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), {
      taskPage: taskPage.page,
      taskSearch: listSearch.trim(),
      taskStatus: listStatus,
      taskBatch: listBatchId,
      taskType: listTaskType,
    }), { scroll: false });
  }, [listBatchId, listSearch, listStatus, listTaskType, pathname, router, taskPage.page]);

  useEffect(() => {
    const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); setListSearch(current.get("taskSearch") ?? ""); setListStatus(allowedValue(current.get("taskStatus"), ["", "pending", "assigned", "in_progress", "awaiting_review", "completed", "cancelled"] as const, "")); setListBatchId(uuidValue(current.get("taskBatch"))); setListTaskType(allowedValue(current.get("taskType"), ["", taskType] as const, "")); }, 0);
    return () => globalThis.clearTimeout(timer);
  }, [queryString, taskType]);

  useEffect(() => {
    const requestedPage = positiveInt(searchParams.get("taskPage"), 1);
    const timer = globalThis.setTimeout(() => onTaskPage(requestedPage, listFilters), 0);
    return () => globalThis.clearTimeout(timer);
    // URL-backed filters are intentionally hydrated once when the task section mounts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id]);

  const projectLocked = ["paused", "completed", "archived"].includes(project.status);

  async function createIndividual(event: FormEvent) {
    event.preventDefault();
    const nextErrors = validateTaskDraft(draft, taskType);
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;
    setSubmitting(true);
    setRequestError("");
    try {
      await apiRequest<Task>(`/admin/projects/${project.id}/tasks`, {
        method: "POST",
        body: JSON.stringify(taskPayload(draft, taskType)),
      });
      await onTasksRefresh(listFilters);
      setDraft(newTaskDraft(taskType));
      setProgress("Task created successfully.");
      await onReadinessChanged();
    } catch (cause) {
      setRequestError(cause instanceof Error ? cause.message : "Unable to create task.");
    } finally {
      setSubmitting(false);
    }
  }

  async function createBatch(event: FormEvent) {
    event.preventDefault();
    const batchErrors: TaskDraftErrors = {};
    if (!batchName.trim()) batchErrors.batchName = "Batch name is required.";
    batchDrafts.forEach((entry, index) => {
      for (const [field, message] of Object.entries(validateTaskDraft(entry, taskType))) {
        batchErrors[`batch.${index}.${field}`] = `Task ${index + 1}: ${message}`;
      }
    });
    const externalIds = batchDrafts.map((entry) => entry.externalId.trim());
    if (new Set(externalIds).size !== externalIds.length) {
      batchErrors.batchEntries = "Every task in the batch needs a unique external ID.";
    }
    setErrors(batchErrors);
    if (Object.keys(batchErrors).length) return;
    setSubmitting(true);
    setRequestError("");
    setProgress(`Creating ${batchDrafts.length} tasks atomically…`);
    try {
      const created = await apiRequest<{ batch: TaskBatch; tasks: Task[] }>(
        `/admin/projects/${project.id}/batches/with-tasks`,
        {
          method: "POST",
          body: JSON.stringify({
            name: batchName.trim(),
            description: batchDescription.trim() || null,
            tasks: batchDrafts.map((entry) => {
              const payload = taskPayload(entry, taskType);
              return { ...payload, batch_id: null };
            }),
          }),
        },
      );
      onBatchesChanged([created.batch, ...batches]);
      await onTasksRefresh(listFilters);
      setProgress(`${created.tasks.length} of ${created.tasks.length} tasks created successfully.`);
      setBatchName("");
      setBatchDescription("");
      setBatchDrafts([newTaskDraft(taskType)]);
      await onReadinessChanged();
    } catch (cause) {
      setProgress(`0 of ${batchDrafts.length} tasks created. No changes were saved.`);
      setRequestError(cause instanceof Error ? cause.message : "Unable to create task batch.");
    } finally {
      setSubmitting(false);
    }
  }

  async function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editingDraft) return;
    const nextErrors = validateTaskDraft(editingDraft, taskType);
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;
    setSubmitting(true);
    try {
      const updated = await apiRequest<Task>(
        `/admin/projects/${project.id}/tasks/${editingId}`,
        { method: "PUT", body: JSON.stringify(taskPayload(editingDraft, taskType)) },
      );
      onTasksChanged(tasks.map((task) => task.id === updated.id ? updated : task));
      await onTasksRefresh(listFilters);
      setEditingId("");
      setEditingDraft(null);
      setRequestError("");
    } catch (cause) {
      setRequestError(cause instanceof Error ? cause.message : "Unable to update task.");
    } finally {
      setSubmitting(false);
    }
  }

  async function cancelTask(task: Task) {
    setRequestError("");
    try {
      const updated = await apiRequest<Task>(
        `/admin/projects/${project.id}/tasks/${task.id}/cancel`,
        { method: "POST" },
      );
      onTasksChanged(tasks.map((entry) => entry.id === updated.id ? updated : entry));
      await onTasksRefresh(listFilters);
      await onReadinessChanged();
    } catch (cause) {
      setRequestError(cause instanceof Error ? cause.message : "Unable to cancel task.");
    }
  }

  async function removeTask(task: Task) {
    setRequestError("");
    try {
      await apiRequest(`/admin/projects/${project.id}/tasks/${task.id}`, { method: "DELETE" });
      onTasksChanged(tasks.filter((entry) => entry.id !== task.id));
      await onTasksRefresh(listFilters);
      await onReadinessChanged();
    } catch (cause) {
      setRequestError(cause instanceof Error ? cause.message : "Unable to remove task.");
    }
  }

  return (
    <section className="space-y-6">
      <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-5">
        <h2 className="text-xl font-semibold">Task and media ingestion</h2>
        <p className="mt-2 text-sm text-slate-400">
          {project.name} · {labelForTaskType(taskType)} · structured browser-loadable media only
        </p>
        {projectLocked ? (
          <p className="mt-4 rounded-lg bg-amber-950/60 p-3 text-sm text-amber-200" role="alert">
            Tasks cannot be created while this project is {project.status}.
          </p>
        ) : null}
        <div className="mt-4 flex gap-2">
          <button className={modeButton(mode === "individual")} onClick={() => setMode("individual")} type="button">Individual task</button>
          <button className={modeButton(mode === "batch")} onClick={() => setMode("batch")} type="button">Task batch</button>
        </div>
      </div>

      {mode === "individual" ? (
        <form className="space-y-5 rounded-xl border border-slate-800 p-5" onSubmit={createIndividual}>
          <TaskFields
            batches={batches}
            draft={draft}
            errors={errors}
            onChange={setDraft}
            taskType={taskType}
          />
          <button aria-busy={submitting} className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50" disabled={submitting || projectLocked}>
            {submitting ? "Creating…" : "Create task"}
          </button>
        </form>
      ) : (
        <form className="space-y-5 rounded-xl border border-slate-800 p-5" onSubmit={createBatch}>
          <Field label="Batch name" error={errors.batchName}>
            <input aria-label="Batch name" className={inputClass} onChange={(event) => setBatchName(event.target.value)} value={batchName} />
          </Field>
          <Field label="Batch description">
            <textarea aria-label="Batch description" className={inputClass} onChange={(event) => setBatchDescription(event.target.value)} value={batchDescription} />
          </Field>
          {batchDrafts.map((entry, index) => (
            <div className="rounded-xl border border-slate-700 p-4" key={index}>
              <div className="mb-4 flex items-center justify-between">
                <h3 className="font-semibold">Task {index + 1}</h3>
                {batchDrafts.length > 1 ? <button className="text-sm text-rose-300" onClick={() => setBatchDrafts((current) => current.filter((_, itemIndex) => itemIndex !== index))} type="button">Remove entry</button> : null}
              </div>
              <TaskFields
                batches={[]}
                draft={entry}
                errors={Object.fromEntries(Object.entries(errors).filter(([key]) => key.startsWith(`batch.${index}.`)).map(([key, value]) => [key.replace(`batch.${index}.`, ""), value]))}
                onChange={(updated) => setBatchDrafts((current) => current.map((item, itemIndex) => itemIndex === index ? updated : item))}
                taskType={taskType}
              />
            </div>
          ))}
          {errors.batchEntries ? <p className="text-sm text-rose-300" role="alert">{errors.batchEntries}</p> : null}
          <div className="flex flex-wrap gap-3">
            <button className="rounded-lg border border-slate-700 px-4 py-2" onClick={() => setBatchDrafts((current) => [...current, newTaskDraft(taskType)])} type="button">Add task entry</button>
            <button aria-busy={submitting} className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50" disabled={submitting || projectLocked}>
              {submitting ? "Creating batch…" : "Create batch atomically"}
            </button>
          </div>
        </form>
      )}
      {progress ? <p aria-live="polite" className="rounded-lg bg-slate-900 p-3 text-sm">{progress}</p> : null}
      {requestError ? <ErrorState message={requestError} /> : null}

      <div>
        <div className="flex items-center justify-between gap-3"><h2 className="text-xl font-semibold">Created tasks</h2><button className="rounded bg-slate-700 px-3 py-2 text-sm" disabled={taskLoading} onClick={() => void onTasksRefresh(listFilters)} type="button">Refresh</button></div>
        <div className="mt-4 grid gap-3 md:grid-cols-5">
          <input aria-label="Search task external ID" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setListSearch(event.target.value)} placeholder="External ID" value={listSearch} />
          <select aria-label="Task status filter" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setListStatus(event.target.value)} value={listStatus}><option value="">All statuses</option>{(["pending", "assigned", "in_progress", "awaiting_review", "completed", "cancelled"] satisfies TaskStatus[]).map((status) => <option key={status} value={status}>{displayLabel(status)}</option>)}</select>
          <select aria-label="Task batch filter" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setListBatchId(event.target.value)} value={listBatchId}><option value="">All batches</option>{batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name}</option>)}</select>
          <select aria-label="Task type filter" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setListTaskType(event.target.value)} value={listTaskType}><option value="">All task types</option><option value={taskType}>{labelForTaskType(taskType)}</option></select>
          <button className="rounded bg-slate-700 px-3 py-2" onClick={() => onTaskPage(1, listFilters)} type="button">Apply filters</button>
        </div>
        <div className="mt-4 space-y-3">
          {tasks.length ? tasks.map((task) => (
            <article className="rounded-xl border border-slate-800 bg-slate-900/40 p-4" key={task.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="font-semibold">{task.external_id}</p>
                  <p className="mt-1 text-sm text-slate-400">
                    {project.name} · {batches.find((batch) => batch.id === task.batch_id)?.name ?? "No batch"} · {labelForTaskType(task.task_type)}
                  </p>
                </div>
                <TaskStatusBadge status={task.status} />
              </div>
              {task.status === "pending" ? (
                <div className="mt-4 flex gap-3">
                  <button className="text-sm text-sky-300" onClick={() => { setEditingId(task.id); setEditingDraft(draftFromTask(task)); setErrors({}); }} type="button">Edit</button>
                  <button className="text-sm text-amber-300" onClick={() => void cancelTask(task)} type="button">Cancel</button>
                  <button className="text-sm text-rose-300" onClick={() => void removeTask(task)} type="button">Remove</button>
                </div>
              ) : null}
              {editingId === task.id && editingDraft ? (
                <form className="mt-5 space-y-4 border-t border-slate-800 pt-5" onSubmit={saveEdit}>
                  <TaskFields batches={batches} draft={editingDraft} errors={errors} onChange={setEditingDraft} taskType={taskType} />
                  <div className="flex gap-3">
                    <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Save task</button>
                    <button className="rounded-lg border border-slate-700 px-4 py-2" onClick={() => { setEditingId(""); setEditingDraft(null); }} type="button">Discard</button>
                  </div>
                </form>
              ) : null}
            </article>
          )) : <EmptyState detail="Create an individual task or an atomic task batch." title="No tasks" />}
        </div>
        <div className="mt-4"><PaginationControls loading={taskLoading} onPage={(nextPage) => onTaskPage(nextPage, listFilters)} page={taskPage.page} pages={taskPage.pages} total={taskPage.total}/></div>
      </div>
    </section>
  );
}

function TaskFields({ batches, draft, errors, onChange, taskType }: { batches: TaskBatch[]; draft: TaskDraft; errors: TaskDraftErrors; onChange: (draft: TaskDraft) => void; taskType: TaskType }) {
  const updateItem = (index: number, update: Partial<MediaItem>) => onChange({ ...draft, items: draft.items.map((entry, itemIndex) => itemIndex === index ? { ...entry, ...update } : entry) });
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-3">
        <Field label="External ID" error={errors.externalId}><input aria-label="External ID" className={inputClass} onChange={(event) => onChange({ ...draft, externalId: event.target.value })} value={draft.externalId} /></Field>
        <Field label="Task type"><input aria-label="Task type" className={inputClass} disabled value={labelForTaskType(taskType)} /></Field>
        <Field label="Priority" error={errors.priority}><input aria-label="Priority" className={inputClass} min="0" onChange={(event) => onChange({ ...draft, priority: event.target.value })} type="number" value={draft.priority} /></Field>
      </div>
      {batches.length ? <Field label="Batch"><select aria-label="Batch" className={inputClass} onChange={(event) => onChange({ ...draft, batchId: event.target.value })} value={draft.batchId}><option value="">No batch</option>{batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name}</option>)}</select></Field> : null}
      <fieldset className="grid gap-4 rounded-xl border border-slate-800 p-4 md:grid-cols-3">
        <legend className="px-2 font-semibold">Source configuration</legend>
        <Field label="Source name"><input aria-label="Source name" className={inputClass} onChange={(event) => onChange({ ...draft, sourceName: event.target.value })} value={draft.sourceName} /></Field>
        <Field label="Source reference"><input aria-label="Source reference" className={inputClass} onChange={(event) => onChange({ ...draft, sourceReference: event.target.value })} value={draft.sourceReference} /></Field>
        <Field label="Source language"><input aria-label="Source language" className={inputClass} onChange={(event) => onChange({ ...draft, sourceLanguage: event.target.value })} placeholder="en-US" value={draft.sourceLanguage} /></Field>
      </fieldset>
      <fieldset className="space-y-4 rounded-xl border border-slate-800 p-4">
        <legend className="px-2 font-semibold">Task media</legend>
        {errors.items ? <p className="text-sm text-rose-300" role="alert">{errors.items}</p> : null}
        {draft.items.map((entry, index) => (
          <div className="grid gap-4 rounded-lg bg-slate-900/60 p-4 md:grid-cols-2" key={`${entry.id}-${index}`}>
            <Field label={`Media ${index + 1} label`} error={errors[`item.${index}.label`]}><input aria-label={`Media ${index + 1} label`} className={inputClass} onChange={(event) => updateItem(index, { label: event.target.value })} value={entry.label} /></Field>
            {taskType === "multimodal" ? <Field label={`Media ${index + 1} type`}><select aria-label={`Media ${index + 1} type`} className={inputClass} onChange={(event) => { const mediaType = event.target.value as MediaItem["media_type"]; updateItem(index, { media_type: mediaType, text: mediaType === "text" ? "" : null, url: mediaType === "text" ? null : "" }); }} value={entry.media_type}>{["text", "image", "audio", "video"].map((value) => <option key={value}>{value}</option>)}</select></Field> : null}
            <Field label={entry.media_type === "text" ? `Media ${index + 1} text` : `Media ${index + 1} HTTPS URL`} error={errors[`item.${index}.content`]}>
              {entry.media_type === "text" ? <textarea aria-label={`Media ${index + 1} text`} className={inputClass} onChange={(event) => updateItem(index, { text: event.target.value })} value={entry.text ?? ""} /> : <input aria-label={`Media ${index + 1} HTTPS URL`} className={inputClass} onChange={(event) => updateItem(index, { url: event.target.value })} placeholder="https://media.example.com/file" value={entry.url ?? ""} />}
            </Field>
            <Field label={`Media ${index + 1} language`}><input aria-label={`Media ${index + 1} language`} className={inputClass} onChange={(event) => updateItem(index, { language: event.target.value })} placeholder="en-US" value={entry.language ?? ""} /></Field>
            {entry.media_type === "image" ? <Field label={`Media ${index + 1} alternative text`}><input aria-label={`Media ${index + 1} alternative text`} className={inputClass} onChange={(event) => updateItem(index, { alt_text: event.target.value })} value={entry.alt_text ?? ""} /></Field> : null}
            <label className="flex items-center gap-2 text-sm text-slate-300"><input checked={entry.copy_allowed} onChange={(event) => updateItem(index, { copy_allowed: event.target.checked })} type="checkbox" />Allow text copying</label>
          </div>
        ))}
        {taskType === "multimodal" && draft.items.length < 8 ? <button className="text-sm text-sky-300" onClick={() => onChange({ ...draft, items: [...draft.items, { ...newTaskDraft("image").items[0], id: `media_${draft.items.length + 1}`, label: `Media ${draft.items.length + 1}` }] })} type="button">Add media item</button> : null}
      </fieldset>
      <fieldset className="space-y-3 rounded-xl border border-slate-800 p-4">
        <legend className="px-2 font-semibold">Metadata</legend>
        {errors.metadata ? <p className="text-sm text-rose-300" role="alert">{errors.metadata}</p> : null}
        {draft.metadata.map((entry, index) => <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto]" key={index}><input aria-label={`Metadata ${index + 1} key`} className={inputClass} onChange={(event) => onChange({ ...draft, metadata: draft.metadata.map((item, itemIndex) => itemIndex === index ? { ...item, key: event.target.value } : item) })} placeholder="Key" value={entry.key} /><input aria-label={`Metadata ${index + 1} value`} className={inputClass} onChange={(event) => onChange({ ...draft, metadata: draft.metadata.map((item, itemIndex) => itemIndex === index ? { ...item, value: event.target.value } : item) })} placeholder="Value" value={entry.value} /><button className="text-sm text-rose-300" onClick={() => onChange({ ...draft, metadata: draft.metadata.filter((_, itemIndex) => itemIndex !== index) })} type="button">Remove</button></div>)}
        <button className="text-sm text-sky-300" onClick={() => onChange({ ...draft, metadata: [...draft.metadata, { key: "", value: "" }] })} type="button">Add metadata</button>
      </fieldset>
    </div>
  );
}

function Field({ label, error, children }: { label: string; error?: string; children: React.ReactNode }) {
  return <label className="block text-sm text-slate-300">{label}{children}{error ? <span className="mt-1 block text-rose-300" role="alert">{error}</span> : null}</label>;
}

function labelForTaskType(taskType: TaskType) {
  return taskType.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function modeButton(selected: boolean) {
  return `rounded-lg px-3 py-2 text-sm ${selected ? "bg-sky-500 font-semibold text-slate-950" : "bg-slate-800 text-slate-200"}`;
}

const inputClass = "mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 disabled:opacity-60";
