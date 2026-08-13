"use client";

import type { Page, Project, ProjectStatus } from "@rubricflow/types";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";

import { DashboardShell } from "../../../../../components/dashboard-shell";
import { PaginationControls } from "../../../../../components/pagination-controls";
import { ProjectForm } from "../../../../../components/project-form";
import { ProjectList } from "../../../../../components/project-list";
import { EmptyState, ErrorState, LoadingState } from "../../../../../components/request-state";
import { apiRequest } from "../../../../../lib/auth";
import { allowedValue, positiveInt, replaceListQuery } from "../../../../../lib/list-state";

const statuses = ["", "draft", "active", "paused", "completed", "archived"] as const;

export default function ProjectsPage() {
  const organizationId = useParams<{ organizationId: string }>().organizationId;
  const router = useRouter(); const pathname = usePathname(); const query = useSearchParams();
  const [result, setResult] = useState<Page<Project> | null>(null);
  const [page, setPage] = useState(() => positiveInt(query.get("page"), 1));
  const [pageSize, setPageSize] = useState(() => positiveInt(query.get("pageSize"), 25, 100));
  const [search, setSearch] = useState(query.get("search") ?? ""); const [draftSearch, setDraftSearch] = useState(search);
  const [status, setStatus] = useState(() => allowedValue(query.get("status"), statuses, ""));
  const [loading, setLoading] = useState(true); const [error, setError] = useState("");
  const queryString = query.toString();
  const load = useCallback(async (nextPage = page) => {
    setLoading(true); setError(""); const params = new URLSearchParams({ page: String(nextPage), page_size: String(pageSize) });
    if (search) params.set("search", search); if (status) params.set("status", status);
    try { const loaded = await apiRequest<Page<Project>>(`/admin/organizations/${organizationId}/projects?${params}`); if (loaded.pages && nextPage > loaded.pages) { setPage(loaded.pages); return; } if (!loaded.pages && nextPage > 1) { setPage(1); return; } setResult(loaded); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load projects."); }
    finally { setLoading(false); }
  }, [organizationId, page, pageSize, search, status]);
  useEffect(() => { const timer = globalThis.setTimeout(() => void load(), 0); return () => globalThis.clearTimeout(timer); }, [load]);
  useEffect(() => { router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), { page, pageSize, search, status })); }, [page, pageSize, pathname, router, search, status]);
  useEffect(() => { const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); const nextSearch = current.get("search") ?? ""; setPage(positiveInt(current.get("page"), 1)); setPageSize(positiveInt(current.get("pageSize"), 25, 100)); setSearch(nextSearch); setDraftSearch(nextSearch); setStatus(allowedValue(current.get("status"), statuses, "")); }, 0); return () => globalThis.clearTimeout(timer); }, [queryString]);
  return <DashboardShell title="Projects"><div className="grid gap-8 lg:grid-cols-[1fr_22rem]"><section className="space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-2xl font-semibold">Organization projects</h2><Link className="rounded-lg border border-sky-700 px-3 py-2 text-sm font-semibold text-sky-200" href={`/admin/workforce?organization_id=${organizationId}`}>Manage workforce</Link></div><form className="flex flex-wrap gap-2" onSubmit={(event) => { event.preventDefault(); setSearch(draftSearch.trim()); setPage(1); }}><input aria-label="Search projects" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setDraftSearch(event.target.value)} placeholder="Search name or slug" value={draftSearch}/><select aria-label="Project status" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setStatus(event.target.value as typeof status); setPage(1); }} value={status}><option value="">All statuses</option>{statuses.slice(1).map((value) => <option key={value}>{value}</option>)}</select><select aria-label="Project page size" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} value={pageSize}>{[10,25,50,100].map((size) => <option key={size}>{size}</option>)}</select><button className="rounded bg-sky-600 px-3 py-2">Search</button><button className="rounded bg-slate-700 px-3 py-2" disabled={loading} onClick={() => void load()} type="button">Refresh</button></form>{loading ? <LoadingState/> : result?.items.length ? <ProjectList projects={result.items}/> : <EmptyState title="No projects found" detail="Create a project or change the filters."/>}{error ? <ErrorState message={error}/> : null}{result ? <PaginationControls loading={loading} onPage={setPage} page={page} pages={result.pages} total={result.total}/> : null}</section><ProjectForm organizationId={organizationId} onCreated={(project) => router.push(`/admin/projects/${project.id}`)}/></div></DashboardShell>;
}
