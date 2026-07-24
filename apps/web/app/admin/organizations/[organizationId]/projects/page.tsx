"use client";

import type { Page, Project } from "@rubricflow/types";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../../../../components/dashboard-shell";
import { ProjectForm } from "../../../../../components/project-form";
import { ProjectList } from "../../../../../components/project-list";
import { ErrorState, LoadingState } from "../../../../../components/request-state";
import { apiRequest } from "../../../../../lib/auth";

export default function ProjectsPage() {
  const params = useParams<{ organizationId: string }>();
  const router = useRouter();
  const organizationId = params.organizationId;
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<Page<Project>>(`/admin/organizations/${organizationId}/projects`)
      .then((result) => setProjects(result.items))
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load projects."))
      .finally(() => setLoading(false));
  }, [organizationId]);

  return (
    <DashboardShell title="Projects">
      <div className="grid gap-8 lg:grid-cols-[1fr_22rem]">
        <section>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-2xl font-semibold">Organization projects</h2>
            <Link
              className="rounded-lg border border-sky-700 px-3 py-2 text-sm font-semibold text-sky-200"
              href="/admin/workforce"
            >
              Manage workforce
            </Link>
          </div>
          <div className="mt-6">{loading ? <LoadingState /> : <ProjectList projects={projects} />}</div>
        </section>
        <ProjectForm
          organizationId={organizationId}
          onCreated={(project) => {
            setProjects([project, ...projects]);
            router.push(`/admin/projects/${project.id}`);
          }}
        />
      </div>
      {error ? <div className="mt-6"><ErrorState message={error} /></div> : null}
    </DashboardShell>
  );
}
