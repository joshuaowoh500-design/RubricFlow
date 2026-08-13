import type { Project } from "@rubricflow/types";
import Link from "next/link";

import { displayLabel } from "../lib/display";

import { EmptyState } from "./request-state";

export function ProjectList({ projects }: { projects: Project[] }) {
  if (!projects.length) {
    return <EmptyState title="No projects" detail="Create the first project in this organization." />;
  }
  return (
    <div className="grid gap-3">
      {projects.map((project) => (
        <Link
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 transition hover:border-sky-700"
          href={`/admin/projects/${project.id}`}
          key={project.id}
        >
          <div className="flex items-center justify-between gap-4">
            <div>
              <h3 className="font-semibold">{project.name}</h3>
              <p className="mt-1 text-sm text-slate-400">{displayLabel(project.project_type)}</p>
            </div>
            <span className="rounded-full bg-slate-800 px-3 py-1 text-xs uppercase tracking-wide text-slate-300">
              {displayLabel(project.status)}
            </span>
          </div>
        </Link>
      ))}
    </div>
  );
}
