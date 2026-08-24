"use client";

import type { AssignmentQueueItem, AssignmentStatus, Page } from "@rubricflow/types";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { DashboardShell } from "../../components/dashboard-shell";
import { PaginationControls } from "../../components/pagination-controls";
import { EmptyState, ErrorState, LoadingState } from "../../components/request-state";
import { TaskQueue } from "../../components/task-queue";
import { apiRequest } from "../../lib/auth";
import { displayLabel } from "../../lib/display";
import { allowedValue, positiveInt, replaceListQuery } from "../../lib/list-state";

export default function AnnotatorDashboard() {
  const router = useRouter(); const pathname = usePathname(); const query = useSearchParams();
  const [result, setResult] = useState<Page<AssignmentQueueItem> | null>(null);
  const [page, setPage] = useState(() => positiveInt(query.get("page"), 1));
  const [pageSize, setPageSize] = useState(() => positiveInt(query.get("pageSize"), 25, 100));
  const [status, setStatus] = useState<string>(() => allowedValue(query.get("status"), ["", "assigned", "in_progress", "returned", "submitted", "approved", "cancelled", "expired"] as const, ""));
  const [loading, setLoading] = useState(true); const [error, setError] = useState("");
  const queryString = query.toString();
  const load = useCallback(async (nextPage = page) => {
    setLoading(true); setError(""); const params = new URLSearchParams({ page: String(nextPage), page_size: String(pageSize) }); if (status) params.set("status", status);
    try { const loaded = await apiRequest<Page<AssignmentQueueItem>>(`/annotator/assignments?${params}`); if (loaded.pages && nextPage > loaded.pages) { setPage(loaded.pages); return; } if (!loaded.pages && nextPage > 1) { setPage(1); return; } setResult(loaded); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load assignments."); }
    finally { setLoading(false); }
  }, [page, pageSize, status]);
  useEffect(() => { const timer = globalThis.setTimeout(() => void load(), 0); return () => globalThis.clearTimeout(timer); }, [load]);
  useEffect(() => { router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), { page, pageSize, status })); }, [page, pageSize, pathname, router, status]);
  useEffect(() => { const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); setPage(positiveInt(current.get("page"), 1)); setPageSize(positiveInt(current.get("pageSize"), 25, 100)); setStatus(allowedValue(current.get("status"), ["", "assigned", "in_progress", "returned", "submitted", "approved", "cancelled", "expired"] as const, "")); }, 0); return () => globalThis.clearTimeout(timer); }, [queryString]);
  return <DashboardShell title="Annotator task queue"><h2 className="text-2xl font-semibold">Assigned work</h2><p className="mt-2 text-slate-400">Open a task to evaluate its source data. Returned work includes reviewer feedback and must be resubmitted after correction.</p><div className="my-5 flex flex-wrap gap-2"><select aria-label="Assignment status" className="rounded border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setStatus(event.target.value); setPage(1); }} value={status}><option value="">All statuses</option>{["assigned","in_progress","returned","submitted","approved","cancelled","expired"].map((value) => <option key={value} value={value}>{displayLabel(value)}</option>)}</select><select aria-label="Queue page size" className="rounded border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} value={pageSize}>{[10,25,50,100].map((size) => <option key={size}>{size}</option>)}</select><button className="rounded bg-slate-700 px-3 py-2" disabled={loading} onClick={() => void load()} type="button">Refresh</button></div>{loading ? <LoadingState/> : result?.items.length ? <TaskQueue assignments={result.items}/> : <EmptyState title="No assigned work" detail="No assignments match this queue state."/>}{error ? <div className="mt-6"><ErrorState message={error}/></div> : null}{result ? <div className="mt-5"><PaginationControls loading={loading} onPage={setPage} page={page} pages={result.pages} total={result.total}/></div> : null}</DashboardShell>;
}
