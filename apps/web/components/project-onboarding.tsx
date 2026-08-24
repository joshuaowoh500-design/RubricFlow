"use client";

import type {
  Project,
  ProjectReadiness,
  ProjectReadinessAction,
  ProjectStatus,
} from "@rubricflow/types";
import Link from "next/link";
import { useState } from "react";

import { apiRequest } from "../lib/auth";
import { displayLabel } from "../lib/display";
import { ErrorState } from "./request-state";

const actionLabels: Record<ProjectReadinessAction, string> = {
  settings: "Configure settings",
  workforce: "Manage workforce",
  rubrics: "Open rubrics",
  tasks: "Open tasks",
  assignments: "Open assignments",
};

export function ProjectOnboarding({
  project,
  readiness,
  onNavigate,
  onProjectChange,
  onReadinessChange,
}: {
  project: Project;
  readiness: ProjectReadiness;
  onNavigate: (action: ProjectReadinessAction) => void;
  onProjectChange: (project: Project) => void;
  onReadinessChange: (readiness: ProjectReadiness) => void;
}) {
  const [changingStatus, setChangingStatus] = useState(false);
  const [error, setError] = useState("");

  async function changeStatus(status: ProjectStatus) {
    setChangingStatus(true);
    setError("");
    try {
      const updated = await apiRequest<Project>(`/admin/projects/${project.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      onProjectChange(updated);
      onReadinessChange(
        await apiRequest<ProjectReadiness>(`/admin/projects/${project.id}/readiness`),
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update project status.");
    } finally {
      setChangingStatus(false);
    }
  }

  const isActive = project.status === "active";
  const canActivate =
    readiness.ready_to_activate && readiness.allowed_transitions.includes("active");
  const setupStatus =
    project.status === "draft"
      ? readiness.ready_to_activate
        ? "Ready"
        : "Setup required"
      : displayLabel(project.status);
  const setupStatusClass = isActive
    ? "bg-emerald-950 text-emerald-300"
    : project.status === "draft" && readiness.ready_to_activate
      ? "bg-sky-950 text-sky-300"
      : project.status === "paused"
        ? "bg-amber-950 text-amber-300"
        : "bg-slate-800 text-slate-300";

  return (
    <section
      aria-labelledby="project-onboarding-title"
      className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-400">
            Guided setup
          </p>
          <h2 className="mt-2 text-xl font-semibold" id="project-onboarding-title">
            Project readiness
          </h2>
          <p className="mt-2 max-w-2xl text-sm text-slate-400">
            Complete the required steps in order, then activate the project for production
            work.
          </p>
        </div>
        <span
          className={`rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-wide ${setupStatusClass}`}
        >
          {isActive ? "Active" : setupStatus}
        </span>
      </div>

      <ol className="mt-6 grid gap-3">
        {readiness.items.map((item, index) => (
          <li
            className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-950/70 p-4 sm:flex-row sm:items-center sm:justify-between"
            key={item.key}
          >
            <div className="flex gap-3">
              <span
                aria-hidden="true"
                className={`flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
                  item.complete
                    ? "bg-emerald-950 text-emerald-300"
                    : "bg-slate-800 text-slate-300"
                }`}
              >
                {item.complete ? "✓" : index + 1}
              </span>
              <div>
                <p className="font-medium">
                  {item.label}
                  {!item.required ? (
                    <span className="ml-2 text-xs font-normal text-slate-500">Not required</span>
                  ) : null}
                </p>
                <p className="mt-1 text-sm text-slate-400">{item.detail}</p>
              </div>
            </div>
            {item.action === "workforce" ? (
              <Link
                className="shrink-0 rounded-lg border border-slate-700 px-3 py-2 text-center text-sm font-semibold text-slate-200 hover:border-sky-700"
                href={`/admin/workforce?organization_id=${project.organization_id}&project_id=${project.id}`}
              >
                {actionLabels[item.action]}
              </Link>
            ) : (
              <button
                className="shrink-0 rounded-lg border border-slate-700 px-3 py-2 text-sm font-semibold text-slate-200 hover:border-sky-700"
                onClick={() => onNavigate(item.action)}
                type="button"
              >
                {actionLabels[item.action]}
              </button>
            )}
          </li>
        ))}
      </ol>

      <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-slate-800 pt-5">
        {readiness.allowed_transitions.includes("active") ? (
          <button
            className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:cursor-not-allowed disabled:opacity-50"
            disabled={!canActivate || changingStatus}
            onClick={() => void changeStatus("active")}
            type="button"
          >
            {changingStatus
              ? "Activating…"
              : project.status === "paused"
                ? "Reactivate project"
                : "Activate project"}
          </button>
        ) : null}
        {readiness.allowed_transitions
          .filter((status) => status !== "active")
          .map((status) => (
            <button
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-semibold capitalize text-slate-200 disabled:opacity-50"
              disabled={changingStatus}
              key={status}
              onClick={() => void changeStatus(status)}
              type="button"
            >
              Mark {displayLabel(status)}
            </button>
          ))}
        {!isActive && !readiness.ready_to_activate ? (
          <p className="text-sm text-amber-300" role="status">
            Complete {readiness.activation_blocking_reasons.length} required step(s) before
            activation.
          </p>
        ) : null}
      </div>
      {error ? (
        <div className="mt-4">
          <ErrorState message={error} />
        </div>
      ) : null}
    </section>
  );
}
