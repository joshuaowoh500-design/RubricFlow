"use client";

import type {
  AdminEvaluationSummary,
  Assignment,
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
import { FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";

import { DashboardShell } from "../../../../components/dashboard-shell";
import { EvaluationList } from "../../../../components/evaluation-list";
import { ProjectCompletionSettings } from "../../../../components/project-completion-settings";
import { ProjectOnboarding } from "../../../../components/project-onboarding";
import { EmptyState, ErrorState, LoadingState } from "../../../../components/request-state";
import { RubricBuilder } from "../../../../components/rubric-builder";
import { RubricLifecycleControls } from "../../../../components/rubric-lifecycle-controls";
import { RubricSummary } from "../../../../components/rubric-summary";
import { TaskStatusBadge } from "../../../../components/task-status-badge";
import { apiRequest } from "../../../../lib/auth";

const sections = ["Overview", "Members", "Rubrics", "Task batches", "Tasks", "Assignments", "Evaluations"] as const;
type Section = (typeof sections)[number];

export default function ProjectDetailPage() {
  const projectId = useParams<{ projectId: string }>().projectId;
  const [section, setSection] = useState<Section>("Overview");
  const [project, setProject] = useState<Project | null>(null);
  const [readiness, setReadiness] = useState<ProjectReadiness | null>(null);
  const [members, setMembers] = useState<ProjectMembership[]>([]);
  const [rubrics, setRubrics] = useState<Rubric[]>([]);
  const [batches, setBatches] = useState<TaskBatch[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [evaluations, setEvaluations] = useState<AdminEvaluationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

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
        const [loadedReadiness, memberPage, loadedRubrics, loadedBatches, taskPage, assignmentPage, evaluationPage] = await Promise.all([
          apiRequest<ProjectReadiness>(`/admin/projects/${projectId}/readiness`),
          apiRequest<Page<ProjectMembership>>(`/admin/projects/${projectId}/members`),
          apiRequest<Rubric[]>(`/admin/projects/${projectId}/rubrics`),
          apiRequest<TaskBatch[]>(`/admin/projects/${projectId}/batches`),
          apiRequest<Page<Task>>(`/admin/projects/${projectId}/tasks`),
          apiRequest<Page<Assignment>>(`/admin/projects/${projectId}/assignments`),
          apiRequest<Page<AdminEvaluationSummary>>(`/admin/projects/${projectId}/evaluations`),
        ]);
        setReadiness(loadedReadiness);
        setMembers(memberPage.items);
        setRubrics(loadedRubrics);
        setBatches(loadedBatches);
        setTasks(taskPage.items);
        setAssignments(assignmentPage.items);
        setEvaluations(evaluationPage.items);
      })
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load project."))
      .finally(() => setLoading(false));
  }, [projectId]);

  function navigateForOnboarding(action: ProjectReadinessAction) {
    const destinations: Record<ProjectReadinessAction, Section> = {
      settings: "Overview",
      workforce: "Members",
      rubrics: "Rubrics",
      tasks: "Tasks",
      assignments: "Assignments",
    };
    setSection(destinations[action]);
    if (action === "settings") {
      globalThis.setTimeout(() => {
        document.getElementById("project-settings")?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      }, 0);
    }
  }

  if (loading) return <DashboardShell title="Project"><LoadingState /></DashboardShell>;
  if (!project) return <DashboardShell title="Project"><ErrorState message={error || "Project not found."} /></DashboardShell>;

  return (
    <DashboardShell title={project.name}>
      <div className="mb-8 flex flex-wrap gap-2 border-b border-slate-800 pb-4">
        {sections.map((item) => (
          <button key={item} onClick={() => setSection(item)} className={`rounded-lg px-3 py-2 text-sm ${section === item ? "bg-sky-500 font-semibold text-slate-950" : "bg-slate-900 text-slate-300"}`}>{item}</button>
        ))}
      </div>
      {section === "Overview" ? (
        <Overview
          onChange={setProject}
          onNavigate={navigateForOnboarding}
          onReadinessChange={setReadiness}
          project={project}
          readiness={readiness}
          refreshReadiness={refreshReadiness}
        />
      ) : null}
      {section === "Members" ? <MemberList members={members} /> : null}
      {section === "Rubrics" ? (
        <Rubrics
          initialRubrics={rubrics}
          onChanged={refreshReadiness}
          projectId={projectId}
        />
      ) : null}
      {section === "Task batches" ? <Batches projectId={projectId} batches={batches} onCreate={(batch) => setBatches([batch, ...batches])} /> : null}
      {section === "Tasks" ? <Tasks projectId={projectId} tasks={tasks} onCreate={(task) => setTasks([task, ...tasks])} onChanged={refreshReadiness} /> : null}
      {section === "Assignments" ? <Assignments projectId={projectId} assignments={assignments} tasks={tasks} members={members} onCreate={(assignment) => setAssignments([assignment, ...assignments])} onChanged={refreshReadiness} /> : null}
      {section === "Evaluations" ? <EvaluationList evaluations={evaluations} /> : null}
      {error ? <div className="mt-6"><ErrorState message={error} /></div> : null}
    </DashboardShell>
  );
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

function MemberList({ members }: { members: ProjectMembership[] }) {
  if (!members.length) return <EmptyState title="No project members" detail="Use Workforce management to add eligible organization members to this project." />;
  return <div className="grid gap-3 sm:grid-cols-2">{members.map((member) => <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-4" key={member.id}><p className="font-semibold">{member.display_name}</p><p className="mt-1 text-sm text-slate-300">@{member.username}</p><p className="mt-1 text-sm text-slate-400">{member.email}</p><div className="mt-3 flex gap-2 text-xs uppercase tracking-wide"><span className="rounded-full bg-slate-800 px-2 py-1">{member.project_role}</span><span className={`rounded-full px-2 py-1 ${member.account_status === "active" ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>{member.account_status}</span></div></div>)}</div>;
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
                  v{rubric.version} · {rubric.status}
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

function Batches({ projectId, batches, onCreate }: { projectId: string; batches: TaskBatch[]; onCreate: (batch: TaskBatch) => void }) {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  async function submit(event: FormEvent) { event.preventDefault(); if (!name.trim()) return; try { onCreate(await apiRequest<TaskBatch>(`/admin/projects/${projectId}/batches`, { method: "POST", body: JSON.stringify({ name }) })); setName(""); setError(""); } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to create task batch."); } }
  return <section><form className="mb-5 flex gap-3" onSubmit={submit}><input aria-label="Batch name" className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="Batch name" value={name} onChange={(event) => setName(event.target.value)} /><button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Create batch</button></form>{error ? <ErrorState message={error} /> : null}{batches.length ? batches.map((batch) => <p className="border-b border-slate-800 p-3" key={batch.id}>{batch.name} · {batch.status}</p>) : <EmptyState title="No task batches" detail="Create an optional batch to group task imports." />}</section>;
}

function Tasks({ projectId, tasks, onCreate, onChanged }: { projectId: string; tasks: Task[]; onCreate: (task: Task) => void; onChanged: () => Promise<ProjectReadiness> }) {
  const [externalId, setExternalId] = useState(""); const [payload, setPayload] = useState("{}"); const [metadata, setMetadata] = useState("{}"); const [error, setError] = useState("");
  async function submit(event: FormEvent) { event.preventDefault(); try { const task = await apiRequest<Task>(`/admin/projects/${projectId}/tasks`, { method: "POST", body: JSON.stringify({ external_id: externalId, task_type: "text", source_payload: JSON.parse(payload), metadata: JSON.parse(metadata), priority: 0 }) }); onCreate(task); await onChanged(); setExternalId(""); setError(""); } catch (cause) { setError(cause instanceof SyntaxError ? "Source payload and metadata must be valid JSON objects." : cause instanceof Error ? cause.message : "Unable to create task."); } }
  return <section><form className="grid gap-3 rounded-xl border border-slate-800 p-5" onSubmit={submit}><input aria-label="Task external ID" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="External ID" value={externalId} onChange={(event) => setExternalId(event.target.value)} /><textarea aria-label="Source payload JSON" className="min-h-28 rounded-lg border border-slate-700 bg-slate-950 p-3 font-mono text-sm" value={payload} onChange={(event) => setPayload(event.target.value)} /><textarea aria-label="Metadata JSON" className="min-h-20 rounded-lg border border-slate-700 bg-slate-950 p-3 font-mono text-sm" value={metadata} onChange={(event) => setMetadata(event.target.value)} />{error ? <p role="alert" className="text-sm text-rose-300">{error}</p> : null}<button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Create task</button></form><div className="mt-5">{tasks.length ? tasks.map((task) => <div className="flex items-center justify-between border-b border-slate-800 p-3" key={task.id}><span>{task.external_id}</span><TaskStatusBadge status={task.status} /></div>) : <EmptyState title="No tasks" detail="Create an individual task or use the JSON bulk API." />}</div></section>;
}

function Assignments({ projectId, assignments, tasks, members, onCreate, onChanged }: { projectId: string; assignments: Assignment[]; tasks: Task[]; members: ProjectMembership[]; onCreate: (assignment: Assignment) => void; onChanged: () => Promise<ProjectReadiness> }) {
  const [taskId, setTaskId] = useState(""); const [annotatorId, setAnnotatorId] = useState("");
  const [error, setError] = useState("");
  async function submit(event: FormEvent) { event.preventDefault(); if (!taskId || !annotatorId) return; try { onCreate(await apiRequest<Assignment>(`/admin/tasks/${taskId}/assignments`, { method: "POST", body: JSON.stringify({ annotator_id: annotatorId }) })); await onChanged(); setError(""); } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to create assignment."); } }
  const annotators = members.filter((member) => member.project_role === "annotator" && member.account_status === "active");
  return <section><form className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={submit}><select aria-label="Task" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" value={taskId} onChange={(event) => setTaskId(event.target.value)}><option value="">Select task</option>{tasks.map((task) => <option key={task.id} value={task.id}>{task.external_id}</option>)}</select><select aria-label="Annotator" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" value={annotatorId} onChange={(event) => setAnnotatorId(event.target.value)}><option value="">Select annotator</option>{annotators.map((member) => <option key={member.id} value={member.user_id}>{member.display_name} · @{member.username} · {member.email}</option>)}</select><button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Assign</button></form>{error ? <div className="mt-4"><ErrorState message={error} /></div> : null}<div className="mt-5">{assignments.length ? assignments.map((assignment) => <p className="border-b border-slate-800 p-3" key={assignment.id}>{tasks.find((task) => task.id === assignment.task_id)?.external_id ?? "Task"} · {assignment.status}</p>) : <EmptyState title="No assignments" detail="Assign a project task to an active annotator member." />}</div><p className="sr-only">{projectId}</p></section>;
}
