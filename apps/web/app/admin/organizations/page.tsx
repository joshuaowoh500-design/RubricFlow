"use client";

import type { Organization, Page } from "@rubricflow/types";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { DashboardShell } from "../../../components/dashboard-shell";
import { OrganizationSelector } from "../../../components/organization-selector";
import { PaginationControls } from "../../../components/pagination-controls";
import { EmptyState, ErrorState, LoadingState } from "../../../components/request-state";
import { apiRequest } from "../../../lib/auth";
import { positiveInt, replaceListQuery } from "../../../lib/list-state";

export default function OrganizationsPage() {
  const router = useRouter(); const pathname = usePathname(); const query = useSearchParams();
  const [result, setResult] = useState<Page<Organization> | null>(null);
  const [page, setPage] = useState(() => positiveInt(query.get("page"), 1));
  const [pageSize, setPageSize] = useState(() => positiveInt(query.get("pageSize"), 25, 100));
  const [search, setSearch] = useState(query.get("search") ?? "");
  const [draftSearch, setDraftSearch] = useState(search);
  const [loading, setLoading] = useState(true); const [error, setError] = useState("");
  const [name, setName] = useState(""); const [slug, setSlug] = useState("");
  const queryString = query.toString();

  const load = useCallback(async (nextPage = page) => {
    setLoading(true); setError("");
    const params = new URLSearchParams({ page: String(nextPage), page_size: String(pageSize) });
    if (search) params.set("search", search);
    try {
      const loaded = await apiRequest<Page<Organization>>(`/admin/organizations?${params}`);
      if (loaded.pages && nextPage > loaded.pages) { setPage(loaded.pages); return; }
      if (!loaded.pages && nextPage > 1) { setPage(1); return; }
      setResult(loaded);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load organizations."); }
    finally { setLoading(false); }
  }, [page, pageSize, search]);
  useEffect(() => { const timer = globalThis.setTimeout(() => void load(), 0); return () => globalThis.clearTimeout(timer); }, [load]);
  useEffect(() => { router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), { page, pageSize, search })); }, [page, pageSize, pathname, router, search]);
  useEffect(() => { const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); const nextSearch = current.get("search") ?? ""; setPage(positiveInt(current.get("page"), 1)); setPageSize(positiveInt(current.get("pageSize"), 25, 100)); setSearch(nextSearch); setDraftSearch(nextSearch); }, 0); return () => globalThis.clearTimeout(timer); }, [queryString]);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (name.trim().length < 2 || !/^[a-z0-9][a-z0-9-]+[a-z0-9]$/.test(slug)) { setError("Enter an organization name and a lowercase hyphenated slug."); return; }
    try { const organization = await apiRequest<Organization>("/admin/organizations", { method: "POST", body: JSON.stringify({ name, slug }) }); router.push(`/admin/organizations/${organization.id}/projects`); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to create organization."); }
  }

  return <DashboardShell title="Organizations"><div className="grid gap-8 lg:grid-cols-[1fr_22rem]"><section className="space-y-5"><div><h2 className="text-2xl font-semibold">Choose a workspace</h2><p className="mt-2 text-slate-400">Only organizations where you are an owner or admin are shown.</p></div><form className="flex flex-wrap gap-2" onSubmit={(event) => { event.preventDefault(); const nextSearch = draftSearch.trim(); const target = replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), { page: 1, pageSize, search: nextSearch }); flushSync(() => { setSearch(nextSearch); setPage(1); }); globalThis.history.pushState(null, "", target); }}><input aria-label="Search organizations" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setDraftSearch(event.target.value)} placeholder="Search name or slug" value={draftSearch}/><select aria-label="Organization page size" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} value={pageSize}>{[10,25,50,100].map((size) => <option key={size}>{size}</option>)}</select><button className="rounded bg-sky-600 px-3 py-2">Search</button><button className="rounded bg-slate-700 px-3 py-2" disabled={loading} onClick={() => void load()} type="button">Refresh</button></form>{loading ? <LoadingState /> : result?.items.length ? <OrganizationSelector organizations={result.items} value="" onChange={(id) => router.push(`/admin/organizations/${id}/projects`)} /> : <EmptyState title="No organizations found" detail="Create an organization or change the search."/>}{error ? <ErrorState message={error}/> : null}{result ? <PaginationControls loading={loading} onPage={setPage} page={page} pages={result.pages} total={result.total}/> : null}</section><form className="grid gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5" onSubmit={create}><h3 className="font-semibold">Create organization</h3><input aria-label="Organization name" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="Organization name" value={name} onChange={(event) => setName(event.target.value)}/><input aria-label="Organization slug" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="organization-slug" value={slug} onChange={(event) => setSlug(event.target.value.toLowerCase())}/><button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Create</button></form></div></DashboardShell>;
}
