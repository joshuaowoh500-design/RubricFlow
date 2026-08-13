"use client";

import type { Project, ProjectType } from "@rubricflow/types";
import { FormEvent, useState } from "react";

import { apiRequest } from "../lib/auth";
import { displayLabel } from "../lib/display";

const projectTypes: ProjectType[] = [
  "text_evaluation",
  "image_evaluation",
  "audio_evaluation",
  "video_evaluation",
  "multimodal_evaluation",
  "translation_evaluation",
  "search_quality",
  "safety_evaluation",
  "preference_evaluation",
];

export function ProjectForm({
  organizationId,
  onCreated,
}: {
  organizationId: string;
  onCreated: (project: Project) => void;
}) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [projectType, setProjectType] = useState<ProjectType>("text_evaluation");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (name.trim().length < 2 || !/^[a-z0-9][a-z0-9-]+[a-z0-9]$/.test(slug)) {
      setError("Enter a project name and a lowercase hyphenated slug.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const project = await apiRequest<Project>(`/admin/organizations/${organizationId}/projects`, {
        method: "POST",
        body: JSON.stringify({ name, slug, project_type: projectType }),
      });
      onCreated(project);
      setName("");
      setSlug("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to create project.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="grid gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5" onSubmit={submit}>
      <h3 className="font-semibold">Create project</h3>
      <label className="text-sm text-slate-300">
        Name
        <input
          aria-label="Project name"
          className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <label className="text-sm text-slate-300">
        Slug
        <input
          aria-label="Project slug"
          className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          value={slug}
          onChange={(event) => setSlug(event.target.value.toLowerCase())}
        />
      </label>
      <label className="text-sm text-slate-300">
        Type
        <select
          aria-label="Project type"
          className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          value={projectType}
          onChange={(event) => setProjectType(event.target.value as ProjectType)}
        >
          {projectTypes.map((type) => (
            <option key={type} value={type}>
              {displayLabel(type)}
            </option>
          ))}
        </select>
      </label>
      {error ? <p role="alert" className="text-sm text-rose-300">{error}</p> : null}
      <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-60" disabled={saving}>
        {saving ? "Creating…" : "Create project"}
      </button>
    </form>
  );
}
