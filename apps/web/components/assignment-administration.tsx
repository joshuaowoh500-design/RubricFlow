"use client";

import type {
  AdminAssignment,
  AdminAssignmentDetail,
  AnnotatorWorkload,
  Assignment,
  AssignmentStatus,
  Page,
  Project,
  ProjectMembership,
  Task,
  TaskBatch,
} from "@rubricflow/types";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { apiRequest } from "../lib/auth";
import { displayLabel, formatDateTime, taskLabel, userIdentity } from "../lib/display";
import { allowedValue, positiveInt, replaceListQuery, uuidValue } from "../lib/list-state";
import { PaginationControls } from "./pagination-controls";
import { EmptyState, ErrorState, LoadingState } from "./request-state";

const activeStatuses: AssignmentStatus[] = ["assigned", "in_progress", "returned"];
const inputClass = "rounded-lg border border-slate-700 bg-slate-950 px-3 py-2";

type Props = {
  project: Project;
  tasks: Task[];
  batches: TaskBatch[];
  members: ProjectMembership[];
  initialAssignmentPage: Page<AdminAssignment>;
  onChanged: () => Promise<unknown>;
};

export function AssignmentAdministration({ project, tasks, batches, members, initialAssignmentPage, onChanged }: Props) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [assignments, setAssignments] = useState(initialAssignmentPage.items);
  const [availableTasks, setAvailableTasks] = useState(tasks);
  const [workloads, setWorkloads] = useState<AnnotatorWorkload[]>([]);
  const [taskId, setTaskId] = useState("");
  const [annotatorId, setAnnotatorId] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [selectedTasks, setSelectedTasks] = useState<string[]>([]);
  const [selectedAnnotators, setSelectedAnnotators] = useState<string[]>([]);
  const [batchId, setBatchId] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>(() => allowedValue(searchParams.get("assignmentStatus"), ["", "assigned", "in_progress", "returned", "submitted", "approved", "cancelled", "expired"] as const, ""));
  const [annotatorFilter, setAnnotatorFilter] = useState(() => uuidValue(searchParams.get("assignmentAnnotator")));
  const [taskFilter, setTaskFilter] = useState(() => uuidValue(searchParams.get("assignmentTask")));
  const [batchFilter, setBatchFilter] = useState(() => uuidValue(searchParams.get("assignmentBatch")));
  const [search, setSearch] = useState(() => searchParams.get("assignmentSearch") ?? "");
  const [expiration, setExpiration] = useState<string>(() => allowedValue(searchParams.get("assignmentExpiration"), ["", "active", "expired", "none"] as const, ""));
  const [page, setPage] = useState(() => positiveInt(searchParams.get("assignmentPage"), initialAssignmentPage.page));
  const [pages, setPages] = useState(Math.max(1, initialAssignmentPage.pages));
  const [total, setTotal] = useState(initialAssignmentPage.total);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const [detail, setDetail] = useState<AdminAssignmentDetail | null>(null);
  const [reassigning, setReassigning] = useState<Record<string, string>>({});
  const queryString = searchParams.toString();

  const annotators = useMemo(
    () => members.filter((member) => member.project_role === "annotator" && member.account_status === "active" && member.is_active),
    [members],
  );
  const assignableTasks = availableTasks.filter((task) => !["completed", "cancelled", "awaiting_review"].includes(task.status));
  const bulkTaskIds = batchId ? assignableTasks.filter((task) => task.batch_id === batchId).map((task) => task.id) : selectedTasks;
  const bulkAssignmentCount = bulkTaskIds.length * selectedAnnotators.length;

  async function refresh(nextPage = page) {
    setLoading(true);
    try {
      const query = new URLSearchParams({ page: String(nextPage), page_size: "10" });
      if (statusFilter) query.set("status", statusFilter);
      if (annotatorFilter) query.set("annotator_id", annotatorFilter);
      if (taskFilter) query.set("task_id", taskFilter);
      if (batchFilter) query.set("batch_id", batchFilter);
      if (search.trim()) query.set("search", search.trim());
      if (expiration) query.set("expiration", expiration);
      const response = await apiRequest<Page<AdminAssignment>>(`/admin/projects/${project.id}/assignments?${query}`);
      if (response.pages > 0 && nextPage > response.pages) return refresh(response.pages);
      if (response.pages === 0 && nextPage > 1) return refresh(1);
      setAssignments(response.items); setPage(response.page); setPages(Math.max(1, response.pages)); setTotal(response.total); setError("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load assignments."); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    apiRequest<AnnotatorWorkload[]>(`/admin/projects/${project.id}/assignment-workloads`).then(setWorkloads).catch(() => setWorkloads([]));
  }, [project.id]);

  useEffect(() => {
    router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), {
      assignmentPage: page,
      assignmentSearch: search.trim(),
      assignmentStatus: statusFilter,
      assignmentAnnotator: annotatorFilter,
      assignmentTask: taskFilter,
      assignmentBatch: batchFilter,
      assignmentExpiration: expiration,
    }), { scroll: false });
  }, [annotatorFilter, batchFilter, expiration, page, pathname, router, search, statusFilter, taskFilter]);

  useEffect(() => {
    const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); setPage(positiveInt(current.get("assignmentPage"), 1)); setSearch(current.get("assignmentSearch") ?? ""); setStatusFilter(allowedValue(current.get("assignmentStatus"), ["", "assigned", "in_progress", "returned", "submitted", "approved", "cancelled", "expired"] as const, "")); setAnnotatorFilter(uuidValue(current.get("assignmentAnnotator"))); setTaskFilter(uuidValue(current.get("assignmentTask"))); setBatchFilter(uuidValue(current.get("assignmentBatch"))); setExpiration(allowedValue(current.get("assignmentExpiration"), ["", "active", "expired", "none"] as const, "")); }, 0);
    return () => globalThis.clearTimeout(timer);
  }, [queryString]);

  useEffect(() => {
    if (!["assignmentPage", "assignmentSearch", "assignmentStatus", "assignmentAnnotator", "assignmentTask", "assignmentBatch", "assignmentExpiration"].some((key) => searchParams.has(key))) return;
    const timer = globalThis.setTimeout(() => void refresh(page), 0);
    return () => globalThis.clearTimeout(timer);
    // The URL-backed state is intentionally hydrated once when this section mounts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id]);

  useEffect(() => {
    let cancelled = false;
    async function loadAllTasks() {
      try {
        const loaded: Task[] = [];
        let nextPage = 1;
        let totalPages = 1;
        do {
          const response = await apiRequest<Page<Task>>(`/admin/projects/${project.id}/tasks?page=${nextPage}&page_size=100`);
          loaded.push(...response.items); totalPages = response.pages; nextPage += 1;
        } while (nextPage <= totalPages);
        if (!cancelled) setAvailableTasks(loaded);
      } catch (cause) {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "Unable to load assignable tasks.");
      }
    }
    void loadAllTasks();
    return () => { cancelled = true; };
  }, [project.id]);

  function expirationValue() { return expiresAt ? new Date(expiresAt).toISOString() : null; }

  async function createIndividual(event: FormEvent) {
    event.preventDefault();
    if (!taskId || !annotatorId) { setError("Select both a task and an eligible Annotator."); return; }
    setSubmitting(true);
    try {
      await apiRequest<Assignment>(`/admin/tasks/${taskId}/assignments`, { method: "POST", body: JSON.stringify({ annotator_id: annotatorId, expires_at: expirationValue() }) });
      setResult("Assignment created successfully."); setError(""); setTaskId(""); await refresh(1); await onChanged();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to create assignment."); }
    finally { setSubmitting(false); }
  }

  async function createBulk() {
    const taskIds = bulkTaskIds;
    if (!taskIds.length || !selectedAnnotators.length) { setError("Select tasks or a batch and at least one Annotator."); return; }
    const pairs = taskIds.flatMap((selectedTaskId) => selectedAnnotators.map((selectedAnnotatorId) => ({ task_id: selectedTaskId, annotator_id: selectedAnnotatorId, expires_at: expirationValue() })));
    setSubmitting(true);
    try {
      const created = await apiRequest<Assignment[]>(`/admin/projects/${project.id}/assignments/bulk`, { method: "POST", body: JSON.stringify({ assignments: pairs }) });
      setResult(`${created.length} assignments created successfully from ${taskIds.length} selected tasks; 0 skipped, 0 conflicts, 0 failures.`); setError(""); await refresh(1); await onChanged();
    } catch (cause) { setResult(`0 of ${pairs.length} assignments created. The atomic operation saved no changes.`); setError(cause instanceof Error ? cause.message : "Bulk assignment failed."); }
    finally { setSubmitting(false); }
  }

  async function cancel(assignment: AdminAssignment) {
    if (!globalThis.confirm(`Cancel assignment for ${assignment.annotator_display_name}?`)) return;
    setSubmitting(true);
    try { await apiRequest(`/admin/assignments/${assignment.id}/cancel`, { method: "POST" }); setResult("Assignment cancelled; historical work was preserved."); await refresh(); await onChanged(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to cancel assignment."); }
    finally { setSubmitting(false); }
  }

  async function reassign(assignment: AdminAssignment) {
    const next = reassigning[assignment.id];
    if (!next || !globalThis.confirm(`Reassign ${assignment.task_external_id} and cancel the current active assignment?`)) return;
    setSubmitting(true);
    try { await apiRequest(`/admin/assignments/${assignment.id}/reassign`, { method: "POST", body: JSON.stringify({ annotator_id: next, expires_at: expirationValue() }) }); setResult("Assignment reassigned; the prior assignment remains in history as cancelled."); await refresh(); await onChanged(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to reassign work."); }
    finally { setSubmitting(false); }
  }

  async function showDetail(id: string) {
    try { setDetail(await apiRequest<AdminAssignmentDetail>(`/admin/assignments/${id}`)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load assignment detail."); }
  }

  return <section className="space-y-8">
    <div><h2 className="text-xl font-semibold">Assignment administration</h2><p className="mt-1 text-sm text-slate-400">Create, inspect, cancel, and reassign project work without entering UUIDs.</p></div>
    <form className="grid gap-3 rounded-xl border border-slate-800 p-4 md:grid-cols-4" onSubmit={createIndividual}>
      <select aria-label="Task" className={inputClass} onChange={(event) => setTaskId(event.target.value)} value={taskId}><option value="">Select task</option>{assignableTasks.map((task) => <option key={task.id} value={task.id}>{taskLabel(task.external_id, task.task_type)} · {batches.find((batch) => batch.id === task.batch_id)?.name ?? "No batch"}</option>)}</select>
      <select aria-label="Annotator" className={inputClass} onChange={(event) => setAnnotatorId(event.target.value)} value={annotatorId}><option value="">Select annotator</option>{annotators.map((member) => { const workload = workloads.find((item) => item.annotator_id === member.user_id); return <option key={member.id} value={member.user_id}>{userIdentity(member, { includeEmail: true })} · {workload?.active_count ?? 0} active</option>; })}</select>
      <input aria-label="Assignment expiration" className={inputClass} min={new Date().toISOString().slice(0, 16)} onChange={(event) => setExpiresAt(event.target.value)} type="datetime-local" value={expiresAt} />
      <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50" disabled={submitting}>{submitting ? "Assigning…" : "Create assignment"}</button>
    </form>
    <div className="rounded-xl border border-slate-800 p-4"><h3 className="font-semibold">Bulk assignment</h3><p className="mt-1 text-sm text-slate-400">Selections are committed atomically. Selecting a batch uses all currently assignable tasks in that batch.</p>
      <div className="mt-4 grid gap-4 md:grid-cols-2"><div><select aria-label="Task batch" className={`${inputClass} w-full`} onChange={(event) => { setBatchId(event.target.value); setSelectedTasks([]); }} value={batchId}><option value="">Choose individual tasks</option>{batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name}</option>)}</select><div className="mt-3 max-h-44 space-y-2 overflow-auto">{assignableTasks.map((task) => <label className="flex gap-2 text-sm" key={task.id}><input checked={selectedTasks.includes(task.id)} disabled={Boolean(batchId)} onChange={(event) => setSelectedTasks(event.target.checked ? [...selectedTasks, task.id] : selectedTasks.filter((id) => id !== task.id))} type="checkbox" />{task.external_id}</label>)}</div></div>
      <div className="max-h-52 space-y-2 overflow-auto">{annotators.map((member) => { const workload = workloads.find((item) => item.annotator_id === member.user_id); return <label className="block rounded border border-slate-800 p-2 text-sm" key={member.id}><input className="mr-2" checked={selectedAnnotators.includes(member.user_id)} onChange={(event) => setSelectedAnnotators(event.target.checked ? [...selectedAnnotators, member.user_id] : selectedAnnotators.filter((id) => id !== member.user_id))} type="checkbox" />{member.display_name} · {workload?.active_count ?? 0} active / {workload?.completed_count ?? 0} completed</label>; })}</div></div>
      <p aria-live="polite" className="mt-3 text-sm text-slate-300">{bulkTaskIds.length} tasks selected · {selectedAnnotators.length} Annotators selected · {bulkAssignmentCount} assignments to create</p>
      <button className="mt-4 rounded-lg bg-indigo-500 px-4 py-2 font-semibold disabled:opacity-50" disabled={submitting} onClick={createBulk} type="button">Create bulk assignments</button>
    </div>
    {error ? <ErrorState message={error} /> : null}{result ? <p aria-live="polite" className="rounded-lg bg-emerald-950 p-3 text-emerald-200">{result}</p> : null}
    <div className="grid gap-3 md:grid-cols-6"><input aria-label="Search assignments" className={inputClass} onChange={(event) => setSearch(event.target.value)} placeholder="Task or Annotator" value={search} /><select aria-label="Assignment status" className={inputClass} onChange={(event) => setStatusFilter(event.target.value)} value={statusFilter}><option value="">All statuses</option>{["assigned","in_progress","returned","submitted","approved","cancelled","expired"].map((status) => <option key={status} value={status}>{displayLabel(status)}</option>)}</select><select aria-label="Annotator filter" className={inputClass} onChange={(event) => setAnnotatorFilter(event.target.value)} value={annotatorFilter}><option value="">All Annotators</option>{annotators.map((member) => <option key={member.id} value={member.user_id}>{userIdentity(member, { includeEmail: true })}</option>)}</select><select aria-label="Task filter" className={inputClass} onChange={(event) => setTaskFilter(event.target.value)} value={taskFilter}><option value="">All tasks</option>{tasks.map((task) => <option key={task.id} value={task.id}>{taskLabel(task.external_id, task.task_type)}</option>)}</select><select aria-label="Batch filter" className={inputClass} onChange={(event) => setBatchFilter(event.target.value)} value={batchFilter}><option value="">All batches</option>{batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name}</option>)}</select><select aria-label="Expiration filter" className={inputClass} onChange={(event) => setExpiration(event.target.value)} value={expiration}><option value="">All expirations</option><option value="active">Future expiration</option><option value="expired">Expired</option><option value="none">No expiration</option></select></div>
    <div className="flex gap-2"><button className="rounded bg-slate-700 px-3 py-2" onClick={() => refresh(1)} type="button">Apply filters</button><button className="rounded bg-slate-800 px-3 py-2" onClick={() => refresh(page)} type="button">Refresh</button></div>
    {loading ? <LoadingState /> : assignments.length ? <div className="space-y-3">{assignments.map((assignment) => <article className="rounded-xl border border-slate-800 p-4" key={assignment.id}><div className="flex flex-wrap items-start justify-between gap-3"><div><button className="font-semibold text-sky-300" onClick={() => showDetail(assignment.id)} type="button">{taskLabel(assignment.task_external_id)}</button><p className="text-sm text-slate-400">{userIdentity(assignment, { includeUsername: true })} · {assignment.batch_name ?? "No batch"}</p><p className="text-xs text-slate-500">{displayLabel(assignment.status)} · assigned {formatDateTime(assignment.assigned_at)} · expires {formatDateTime(assignment.expires_at, "Never")}</p><p className="text-xs text-slate-500">Evaluation: {displayLabel(assignment.evaluation_status, "Not started")} · Review: {displayLabel(assignment.review_status, "Not created")}</p></div>{activeStatuses.includes(assignment.status) ? <div className="flex flex-wrap gap-2"><button className="rounded bg-rose-900 px-3 py-2 text-sm" disabled={submitting} onClick={() => cancel(assignment)} type="button">Cancel</button><select aria-label={`Reassign ${assignment.task_external_id}`} className={inputClass} onChange={(event) => setReassigning({ ...reassigning, [assignment.id]: event.target.value })} value={reassigning[assignment.id] ?? ""}><option value="">New Annotator</option>{annotators.filter((member) => member.user_id !== assignment.annotator_id).map((member) => <option key={member.id} value={member.user_id}>{userIdentity(member, { includeEmail: true })}</option>)}</select><button className="rounded bg-amber-700 px-3 py-2 text-sm" disabled={submitting || !reassigning[assignment.id]} onClick={() => reassign(assignment)} type="button">Reassign</button></div> : null}</div></article>)}</div> : <EmptyState title="No assignments" detail="No assignments match the current filters." />}
    <PaginationControls loading={loading} onPage={(nextPage) => void refresh(nextPage)} page={page} pages={pages} total={total} />
    {detail ? <div aria-label="Assignment detail" className="rounded-xl border border-sky-800 p-4"><div className="flex justify-between"><h3 className="font-semibold">Assignment detail</h3><button onClick={() => setDetail(null)} type="button">Close</button></div><p>{userIdentity(detail, { includeUsername: true })} · {taskLabel(detail.task_external_id)} · {detail.project_name} · {detail.batch_name ?? "No batch"}</p><p className="text-sm text-slate-400">Status {displayLabel(detail.status)}; evaluation {displayLabel(detail.evaluation_status, "None")}; review {displayLabel(detail.review_status, "None")}</p><p className="text-sm text-slate-400">Assigned {formatDateTime(detail.assigned_at)}; started {formatDateTime(detail.started_at, "Not started")}; submitted {formatDateTime(detail.submitted_at, "Not submitted")}; expires {formatDateTime(detail.expires_at, "Never")}; updated {formatDateTime(detail.updated_at, "Unknown")}</p><h4 className="mt-4 font-medium">Lifecycle history</h4>{detail.history.length ? detail.history.map((item) => <p className="text-sm" key={`${item.event_type}-${item.created_at}`}>{displayLabel(item.event_type)} · {formatDateTime(item.created_at)}</p>) : <p className="text-sm text-slate-400">No recorded lifecycle events.</p>}</div> : null}
  </section>;
}
