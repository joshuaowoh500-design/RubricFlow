"use client";

import type {
  AdminAssignment,
  Page,
  Project,
  ProjectMembership,
  ProjectReadiness,
  ProjectReadinessAction,
  Rubric,
  RubricCriterion,
  Task,
  TaskBatch,
} from "@rubricflow/types";
import Link from "next/link";
import { FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { AssignmentAdministration } from "../../../../components/assignment-administration";
import { EvaluationAdministration } from "../../../../components/evaluation-administration";
import { DatasetExports } from "../../../../components/dataset-exports";
import { ProjectCompletionSettings } from "../../../../components/project-completion-settings";
import { ProjectOnboarding } from "../../../../components/project-onboarding";
import { ReviewRecovery } from "../../../../components/review-recovery";
import { EmptyState, ErrorState, LoadingState } from "../../../../components/request-state";
import { RubricBuilder } from "../../../../components/rubric-builder";
import { RubricLifecycleControls } from "../../../../components/rubric-lifecycle-controls";
import { RubricSummary } from "../../../../components/rubric-summary";
import { TaskIngestion } from "../../../../components/task-ingestion";
import type { TaskListFilters } from "../../../../components/task-ingestion";
import { apiRequest } from "../../../../lib/auth";
import { displayLabel, roleLabel } from "../../../../lib/display";
import { positiveInt, replaceListQuery } from "../../../../lib/list-state";
import { PROJECT_SECTIONS, projectSectionFromQuery, projectSectionHref, type ProjectSection } from "../../../../lib/navigation";
import { PaginationControls } from "../../../../components/pagination-controls";

export default function ProjectDetailPage() {
  const projectId = useParams<{ projectId: string }>().projectId;
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const section = projectSectionFromQuery(searchParams.get("section"));
  const [project, setProject] = useState<Project | null>(null);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);
  const [memberPage, setMemberPage] = useState<Page<ProjectMembership>>({ items: [], page: 1, page_size: 10, total: 0, pages: 0 });
  const [memberOptions, setMemberOptions] = useState<ProjectMembership[]>([]);
  const [rubrics, setRubrics] = useState<Rubric[]>([]);
  const [batchPage, setBatchPage] = useState<Page<TaskBatch>>({ items: [], page: 1, page_size: 10, total: 0, pages: 0 });
  const [batchOptions, setBatchOptions] = useState<TaskBatch[]>([]);
  const [taskPage, setTaskPage] = useState<Page<Task>>({ items: [], page: 1, page_size: 10, total: 0, pages: 0 });
  const [taskLoading, setTaskLoading] = useState(false);
  const tasks = taskPage.items;
  const [taskOptions, setTaskOptions] = useState<Task[]>([]);
  const [assignmentPage, setAssignmentPage] = useState<Page<AdminAssignment>>({
    items: [],
    page: 1,
    page_size: 25,
    total: 0,
    pages: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  function sectionHref(nextSection: ProjectSection, focus?: string): string {
    return projectSectionHref(pathname, searchParams.toString(), nextSection, focus);
  }

  useEffect(() => {
    if (section !== "overview" || searchParams.get("focus") !== "settings") return;
    const timer = globalThis.setTimeout(() => {
      document.getElementById("project-settings")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 0);
    return () => globalThis.clearTimeout(timer);
  }, [searchParams, section]);

  const refreshReadiness = useCallback(async () => {
    const next = await apiRequest<ProjectReadiness>(
      `/admin/projects/${projectId}/readiness`,
    );
    setReadiness(next);
    return next;
  }, [projectId]);

  useEffect(() => {
    apiRequest<Project>(`/admin/projects/${projectId}`)
      .then(async (loadedProject) => {
        setProject(loadedProject);
        const [loadedReadiness, memberPage, loadedRubrics, loadedBatches, taskPage, assignmentPage, allMembers, allBatches, allTasks] = await Promise.all([
          apiRequest<ProjectReadiness>(`/admin/projects/${projectId}/readiness`),
          apiRequest<Page<ProjectMembership>>(`/admin/projects/${projectId}/members?page_size=10`),
          apiRequest<Rubric[]>(`/admin/projects/${projectId}/rubrics`),
          apiRequest<Page<TaskBatch>>(`/admin/projects/${projectId}/batches?page_size=10`),
          apiRequest<Page<Task>>(`/admin/projects/${projectId}/tasks?page_size=10`),
          apiRequest<Page<AdminAssignment>>(`/admin/projects/${projectId}/assignments`),
          loadAllPages<ProjectMembership>(`/admin/projects/${projectId}/members?membership_status=all`),
          loadAllPages<TaskBatch>(`/admin/projects/${projectId}/batches`),
          loadAllPages<Task>(`/admin/projects/${projectId}/tasks`),
        ]);
        setReadiness(loadedReadiness);
        setMemberPage(memberPage);
        setRubrics(loadedRubrics);
        setBatchPage(loadedBatches);
        setTaskPage(taskPage);
        setAssignmentPage(assignmentPage);
        setMemberOptions(allMembers);
        setBatchOptions(allBatches);
        setTaskOptions(allTasks);
      })
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load project."))
      .finally(() => setLoading(false));
  }, [projectId]);

  function navigateForOnboarding(action: ProjectReadinessAction) {
    const destinations: Record<ProjectReadinessAction, ProjectSection> = {
      settings: "overview",
      workforce: "members",
      rubrics: "rubrics",
      tasks: "tasks",
      assignments: "assignments",
    };
    router.push(sectionHref(destinations[action], action === "settings" ? "settings" : undefined));
  }

  if (loading) return <DashboardShell title="Project"><LoadingState /></DashboardShell>;
  if (!project) return <DashboardShell title="Project"><ErrorState message={error || "Project not found."} /></DashboardShell>;

  return (
    <DashboardShell
      breadcrumbs={[{ label: "Home", href: "/admin" }, { label: "Organizations", href: "/admin/organizations" }, { label: "Organization", href: `/admin/organizations/${project.organization_id}/projects` }, { label: "Project" }, { label: PROJECT_SECTIONS.find((item) => item.key === section)?.label ?? "Overview" }]}
      context={{ organization: { id: project.organization_id }, project: { id: project.id, name: project.name } }}
      title={project.name}
    >
      <nav aria-label="Project sections" className="mb-8 overflow-x-auto border-b border-slate-800 pb-4">
        <ul className="flex min-w-max gap-2">
        {PROJECT_SECTIONS.map((item) => (
          <li key={item.key}><Link aria-current={section === item.key ? "page" : undefined} href={sectionHref(item.key)} className={`inline-flex rounded-lg px-3 py-2 text-sm ${section === item.key ? "bg-sky-500 font-semibold text-slate-950" : "bg-slate-900 text-slate-300 hover:text-white"}`}>{item.label}</Link></li>
        ))}
        </ul>
      </nav>
      {section === "overview" ? (
        <Overview
          onChange={setProject}
          onNavigate={navigateForOnboarding}
          onReadinessChange={setReadiness}
          project={project}
          readiness={readiness}
          refreshReadiness={refreshReadiness}
        />
      ) : null}
      {section === "members" ? <MemberList initialPage={memberPage} onPageChange={setMemberPage} projectId={projectId} /> : null}
      {section === "rubrics" ? (
        <Rubrics
          initialRubrics={rubrics}
          onChanged={refreshReadiness}
          projectId={projectId}
        />
      ) : null}
      {section === "task-batches" ? <Batches projectId={projectId} initialPage={batchPage} onCreated={(batch) => setBatchOptions((current) => [batch, ...current])} onPageChange={setBatchPage} /> : null}
      {section === "tasks" ? (
        <TaskIngestion
          batches={batchOptions}
          onBatchesChanged={setBatchOptions}
          onReadinessChanged={refreshReadiness}
          onTasksChanged={(items) => setTaskPage((current) => ({ ...current, items }))}
          onTaskPage={(page, filters) => void loadTaskPage(page, filters)}
          onTasksRefresh={(filters) => refreshTasks(filters)}
          project={project}
          taskLoading={taskLoading}
          taskPage={taskPage}
          tasks={tasks}
        />
      ) : null}
      {section === "assignments" ? <AssignmentAdministration project={project} initialAssignmentPage={assignmentPage} tasks={taskOptions} batches={batchOptions} members={memberOptions} onChanged={refreshReadiness} /> : null}
      {section === "evaluations" ? <EvaluationAdministration batches={batchOptions} members={memberOptions} projectId={projectId} tasks={taskOptions} /> : null}
      {section === "review-recovery" ? <ReviewRecovery project={project} /> : null}
      {section === "exports" ? <DatasetExports batches={batchOptions} project={project} /> : null}
      {error ? <div className="mt-6"><ErrorState message={error} /></div> : null}
    </DashboardShell>
  );

  async function loadTaskPage(page: number, filters?: TaskListFilters) {
    setTaskLoading(true);
    try {
      const query = new URLSearchParams({ page: String(page), page_size: "10" });
      if (filters?.search.trim()) query.set("external_id", filters.search.trim());
      if (filters?.status) query.set("status", filters.status);
      if (filters?.batchId) query.set("batch_id", filters.batchId);
      if (filters?.taskType) query.set("task_type", filters.taskType);
      const loaded = await apiRequest<Page<Task>>(`/admin/projects/${projectId}/tasks?${query}`);
      if (loaded.pages && page > loaded.pages) return loadTaskPage(loaded.pages, filters);
      if (!loaded.pages && page > 1) return loadTaskPage(1, filters);
      setTaskPage(loaded);
    } finally { setTaskLoading(false); }
  }

  async function refreshTasks(filters?: TaskListFilters) {
    await loadTaskPage(taskPage.page, filters);
    setTaskOptions(await loadAllPages<Task>(`/admin/projects/${projectId}/tasks`));
  }
}

async function loadAllPages<T>(baseUrl: string): Promise<T[]> {
  const items: T[] = [];
  let page = 1;
  let pages = 1;
  do {
    const separator = baseUrl.includes("?") ? "&" : "?";
    const response = await apiRequest<Page<T>>(`${baseUrl}${separator}page=${page}&page_size=100`);
    items.push(...response.items);
    pages = response.pages;
    page += 1;
  } while (page <= pages);
  return items;
}

function Overview({
  project,
  readiness,
  onChange,
  onNavigate,
  onReadinessChange,
  refreshReadiness,
}: {
  project: Project;
  readiness: ProjectReadiness | null;
  onChange: (project: Project) => void;
  onNavigate: (action: ProjectReadinessAction) => void;
  onReadinessChange: (readiness: ProjectReadiness) => void;
  refreshReadiness: () => Promise<ProjectReadiness>;
}) {
  return (
    <section className="space-y-8">
      {readiness ? (
        <ProjectOnboarding
          onNavigate={onNavigate}
          onProjectChange={onChange}
          onReadinessChange={onReadinessChange}
          project={project}
          readiness={readiness}
        />
      ) : (
        <LoadingState />
      )}
      <div>
        <h2 className="text-xl font-semibold">Project details</h2>
        <p className="mt-2 text-slate-400">
          {project.description || "No description provided."}
        </p>
      </div>
      <div id="project-settings">
        <ProjectCompletionSettings
          disabled={project.status === "completed" || project.status === "archived"}
          onChange={onChange}
          onSave={async (settings) => {
            const updated = await apiRequest<Project>(
              `/admin/projects/${project.id}/settings`,
              { method: "PATCH", body: JSON.stringify(settings) },
            );
            await refreshReadiness();
            return updated;
          }}
          project={project}
        />
      </div>
    </section>
  );
}

function MemberList({ projectId, initialPage, onPageChange }: { projectId: string; initialPage: Page<ProjectMembership>; onPageChange: (page: Page<ProjectMembership>) => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [data, setData] = useState(initialPage);
  const [page, setPage] = useState(() => positiveInt(searchParams.get("memberPage"), initialPage.page));
  const [search, setSearch] = useState(() => searchParams.get("memberSearch") ?? "");
  const [role, setRole] = useState(() => searchParams.get("memberRole") ?? "");
  const [membershipStatus, setMembershipStatus] = useState(() => searchParams.get("memberStatus") ?? "all");
  const [accountStatus, setAccountStatus] = useState(() => searchParams.get("memberAccountStatus") ?? "all");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function load(nextPage = page) {
    setLoading(true);
    try {
      const query = new URLSearchParams({ page: String(nextPage), page_size: "10", membership_status: membershipStatus, account_status: accountStatus });
      if (search.trim()) query.set("search", search.trim());
      if (role) query.set("role", role);
      const loaded = await apiRequest<Page<ProjectMembership>>(`/admin/projects/${projectId}/members?${query}`);
      if (loaded.pages > 0 && nextPage > loaded.pages) return load(loaded.pages);
      if (!loaded.pages && nextPage > 1) return load(1);
      setData(loaded); setPage(loaded.page); onPageChange(loaded); setError("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load project members."); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    router.replace(replaceListQuery(pathname, new URLSearchParams(searchParams), { memberPage: page, memberSearch: search.trim(), memberRole: role, memberStatus: membershipStatus === "all" ? "" : membershipStatus, memberAccountStatus: accountStatus === "all" ? "" : accountStatus }), { scroll: false });
  }, [accountStatus, membershipStatus, page, pathname, role, router, search, searchParams]);

  useEffect(() => {
    if (!["memberPage", "memberSearch", "memberRole", "memberStatus", "memberAccountStatus"].some((key) => searchParams.has(key))) return;
    const timer = globalThis.setTimeout(() => void load(page), 0);
    return () => globalThis.clearTimeout(timer);
    // URL-backed state is hydrated once when the tab mounts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  return <section className="space-y-4"><div className="grid gap-3 md:grid-cols-6"><input aria-label="Search project members" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setSearch(event.target.value)} placeholder="Name, username, or email" value={search}/><select aria-label="Project member role" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setRole(event.target.value)} value={role}><option value="">All roles</option><option value="annotator">Annotator</option><option value="reviewer">Reviewer</option><option value="project_manager">Project manager</option></select><select aria-label="Project membership status" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setMembershipStatus(event.target.value)} value={membershipStatus}><option value="all">All memberships</option><option value="active">Active membership</option><option value="inactive">Inactive membership</option></select><select aria-label="Member account status" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setAccountStatus(event.target.value)} value={accountStatus}><option value="all">All accounts</option><option value="active">Active account</option><option value="inactive">Inactive account</option></select><div className="flex gap-2"><button className="rounded bg-slate-700 px-3 py-2" onClick={() => void load(1)} type="button">Apply</button><button className="rounded bg-slate-800 px-3 py-2" onClick={() => void load(page)} type="button">Refresh</button></div></div>{error ? <ErrorState message={error}/> : null}{data.items.length ? <div className="grid gap-3 sm:grid-cols-2">{data.items.map((member) => <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-4" key={member.id}><p className="font-semibold">{member.display_name}</p><p className="mt-1 text-sm text-slate-300">@{member.username}</p><p className="mt-1 text-sm text-slate-400">{member.email}</p><div className="mt-3 flex flex-wrap gap-2 text-xs uppercase tracking-wide"><span className="rounded-full bg-slate-800 px-2 py-1">{roleLabel(member.project_role)}</span><span className={`rounded-full px-2 py-1 ${member.is_active ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>{member.is_active ? "Active membership" : "Inactive membership"}</span><span className={`rounded-full px-2 py-1 ${member.account_status === "active" ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>{displayLabel(member.account_status)} account</span></div></div>)}</div> : <EmptyState title="No project members" detail="Use Workforce management to add eligible organization members to this project." />}<PaginationControls loading={loading} onPage={(nextPage) => void load(nextPage)} page={data.page} pages={data.pages} total={data.total}/></section>;
}

function Rubrics({ projectId, initialRubrics, onChanged }: { projectId: string; initialRubrics: Rubric[]; onChanged: () => Promise<ProjectReadiness> }) {
  const [rubrics, setRubrics] = useState(initialRubrics);
  const [selectedId, setSelectedId] = useState(initialRubrics[0]?.id ?? "");
  const [criteria, setCriteria] = useState<RubricCriterion[]>([]);
  const [criteriaRubricId, setCriteriaRubricId] = useState("");
  const [criteriaError, setCriteriaError] = useState<{ rubricId: string; message: string } | null>(null);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [rubricError, setRubricError] = useState("");
  const selected = rubrics.find((rubric) => rubric.id === selectedId) ?? null;

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    apiRequest<RubricCriterion[]>(`/admin/projects/${projectId}/rubrics/${selectedId}/criteria`)
      .then((loaded) => {
        if (!active) return;
        setCriteria(loaded);
        setCriteriaRubricId(selectedId);
        setCriteriaError(null);
      })
      .catch((cause) => {
        if (!active) return;
        setCriteriaError({
          rubricId: selectedId,
          message: cause instanceof Error ? cause.message : "Unable to load rubric criteria.",
        });
      });
    return () => {
      active = false;
    };
  }, [projectId, selectedId]);

  function replaceRubric(updated: Rubric) {
    setRubrics((current) => current.map((rubric) => rubric.id === updated.id ? updated : rubric));
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setRubricError("Rubric name is required.");
      return;
    }
    setCreating(true);
    setRubricError("");
    try {
      const rubric = await apiRequest<Rubric>(`/admin/projects/${projectId}/rubrics`, { method: "POST", body: JSON.stringify({ name, version: Math.max(0, ...rubrics.map((item) => item.version)) + 1 }) });
      setRubrics((current) => [rubric, ...current]);
      setSelectedId(rubric.id);
      setName("");
      await onChanged();
    } catch (cause) {
      setRubricError(cause instanceof Error ? cause.message : "Unable to create rubric.");
    } finally {
      setCreating(false);
    }
  }
  async function createVersion() {
    if (!selected) return;
    const created = await apiRequest<Rubric>(`/admin/rubrics/${selected.id}/versions`, { method: "POST" });
    setRubrics((current) => [created, ...current]);
    setSelectedId(created.id);
    await onChanged();
  }

  async function publishSelected() {
    if (!selected) return;
    replaceRubric(
      await apiRequest<Rubric>(`/admin/rubrics/${selected.id}/publish`, {
        method: "POST",
      }),
    );
    await onChanged();
  }

  async function archiveSelected() {
    if (!selected) return;
    replaceRubric(
      await apiRequest<Rubric>(`/admin/rubrics/${selected.id}/archive`, {
        method: "POST",
      }),
    );
    await onChanged();
  }

  let selectedContent: ReactNode = null;
  if (selected) {
    if (criteriaError?.rubricId === selected.id) {
      selectedContent = <ErrorState message={criteriaError.message} />;
    } else if (criteriaRubricId !== selected.id) {
      selectedContent = <LoadingState />;
    } else if (selected.status === "draft") {
      selectedContent = (
        <RubricBuilder
          initialCriteria={criteria}
          key={selected.id}
          onCreateVersion={createVersion}
          onPublish={publishSelected}
          onRubricChanged={replaceRubric}
          projectId={projectId}
          rubric={selected}
        />
      );
    } else {
      selectedContent = (
        <>
          <RubricLifecycleControls
            onArchive={archiveSelected}
            onCreateVersion={createVersion}
            onPublish={publishSelected}
            rubric={selected}
          />
          <RubricSummary criteria={criteria} rubric={selected} />
        </>
      );
    }
  }

  return (
    <section className="space-y-6">
      <form className="flex gap-3" onSubmit={submit}>
        <input
          aria-label="Rubric name"
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          disabled={creating}
          onChange={(event) => setName(event.target.value)}
          placeholder="Rubric name"
          value={name}
        />
        <button
          aria-busy={creating}
          className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
          disabled={creating}
        >
          {creating ? "Creating…" : "Create rubric"}
        </button>
      </form>
      {rubricError ? <ErrorState message={rubricError} /> : null}
      {rubrics.length ? (
        <>
          <label className="block max-w-md text-sm text-slate-300">
            Rubric version
            <select
              aria-label="Rubric version"
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setSelectedId(event.target.value)}
              value={selectedId}
            >
              {rubrics.map((rubric) => (
                <option key={rubric.id} value={rubric.id}>
                  v{rubric.version} · {displayLabel(rubric.status)}
                </option>
              ))}
            </select>
          </label>
          {selectedContent}
        </>
      ) : (
        <EmptyState
          detail="Create a rubric to define ordered evaluation criteria."
          title="No rubrics"
        />
      )}
    </section>
  );
}

function Batches({ projectId, initialPage, onCreated, onPageChange }: { projectId: string; initialPage: Page<TaskBatch>; onCreated: (batch: TaskBatch) => void; onPageChange: (page: Page<TaskBatch>) => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [name, setName] = useState("");
  const [search, setSearch] = useState(() => searchParams.get("batchSearch") ?? "");
  const [page, setPage] = useState(() => positiveInt(searchParams.get("batchPage"), initialPage.page));
  const [pageData, setPageData] = useState(initialPage);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function load(nextPage = page) {
    setLoading(true);
    try {
      const query = new URLSearchParams({ page: String(nextPage), page_size: "10" });
      if (search.trim()) query.set("search", search.trim());
      const loaded = await apiRequest<Page<TaskBatch>>(`/admin/projects/${projectId}/batches?${query}`);
      if (loaded.pages > 0 && nextPage > loaded.pages) return load(loaded.pages);
      if (!loaded.pages && nextPage > 1) return load(1);
      setPage(loaded.page); setPageData(loaded); onPageChange(loaded); setError("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load task batches."); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    router.replace(replaceListQuery(pathname, new URLSearchParams(searchParams), { batchPage: page, batchSearch: search.trim() }), { scroll: false });
  }, [page, pathname, router, search, searchParams]);

  useEffect(() => {
    if (!searchParams.has("batchPage") && !searchParams.has("batchSearch")) return;
    const timer = globalThis.setTimeout(() => void load(page), 0);
    return () => globalThis.clearTimeout(timer);
    // URL-backed state is hydrated once when the tab mounts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  async function submit(event: FormEvent) { event.preventDefault(); if (!name.trim()) return; try { const created = await apiRequest<TaskBatch>(`/admin/projects/${projectId}/batches`, { method: "POST", body: JSON.stringify({ name }) }); onCreated(created); setName(""); setError(""); await load(1); } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to create task batch."); } }
  return <section className="space-y-4"><form className="flex gap-3" onSubmit={submit}><input aria-label="Batch name" className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="Batch name" value={name} onChange={(event) => setName(event.target.value)} /><button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Create batch</button></form><div className="flex gap-2"><input aria-label="Search task batches" className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setSearch(event.target.value)} placeholder="Batch name" value={search}/><button className="rounded bg-slate-700 px-3 py-2" onClick={() => void load(1)} type="button">Apply</button><button className="rounded bg-slate-800 px-3 py-2" onClick={() => void load(page)} type="button">Refresh</button></div>{error ? <ErrorState message={error} /> : null}{pageData.items.length ? pageData.items.map((batch) => <p className="border-b border-slate-800 p-3" key={batch.id}>{batch.name} · {displayLabel(batch.status)} · {batch.task_count ?? 0} tasks</p>) : <EmptyState title="No task batches" detail="Create an optional batch to group task imports." />}<PaginationControls loading={loading} onPage={(nextPage) => void load(nextPage)} page={pageData.page} pages={pageData.pages} total={pageData.total}/></section>;
}
