"use client";

import type { Page, ReviewQueueItem } from "@rubricflow/types";
import { FormEvent, useEffect, useState } from "react";

import { apiRequest } from "../lib/auth";
import { DashboardShell } from "./dashboard-shell";
import { ErrorState, LoadingState } from "./request-state";
import { ReviewQueue } from "./review-queue";

type Queue = "pending" | "returned" | "completed" | "all";

export function ReviewerDashboard() {
  const [result, setResult] = useState<Page<ReviewQueueItem> | null>(null);
  const [queue, setQueue] = useState<Queue>("pending");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<"priority" | "submitted_at">("priority");
  const [page, setPage] = useState(1);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({ queue, sort, page: String(page), page_size: "20" });
    if (search) params.set("search", search);
    apiRequest<Page<ReviewQueueItem>>(`/reviewer/reviews?${params}`)
      .then((loaded) => { if (active) setResult(loaded); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : "Unable to load review queue."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [page, queue, refreshKey, search, sort]);
  function applySearch(event: FormEvent) { event.preventDefault(); setLoading(true); setError(""); setPage(1); setSearch(searchDraft.trim()); setRefreshKey((value) => value + 1); }

  return (
    <DashboardShell title="Reviewer dashboard">
      <header><h2 className="text-2xl font-semibold">Evaluation review queue</h2><p className="mt-2 text-slate-400">Validate submitted evaluations and return precise, auditable feedback.</p></header>
      <form className="my-6 grid gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4 md:grid-cols-[1fr_auto_auto_auto]" onSubmit={applySearch}>
        <input aria-label="Search reviews" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search task, project, rubric, or annotator" value={searchDraft} />
        <select aria-label="Review queue" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setLoading(true); setError(""); setPage(1); setQueue(event.target.value as Queue); }} value={queue}><option value="pending">Pending</option><option value="returned">Returned</option><option value="completed">Completed</option><option value="all">All</option></select>
        <select aria-label="Sort reviews" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" onChange={(event) => { setLoading(true); setError(""); setPage(1); setSort(event.target.value as "priority" | "submitted_at"); }} value={sort}><option value="priority">Priority</option><option value="submitted_at">Submission time</option></select>
        <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Search</button>
      </form>
      {loading ? <LoadingState label="Loading reviewer queue…" /> : null}
      {error ? <ErrorState message={error} /> : null}
      {!loading && result ? <ReviewQueue reviews={result.items} /> : null}
      {result && result.pages > 1 ? <nav aria-label="Review queue pagination" className="mt-5 flex items-center justify-between text-sm"><button className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40" disabled={page === 1} onClick={() => { setLoading(true); setPage((value) => value - 1); }} type="button">Previous</button><span>Page {result.page} of {result.pages}</span><button className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40" disabled={page >= result.pages} onClick={() => { setLoading(true); setPage((value) => value + 1); }} type="button">Next</button></nav> : null}
    </DashboardShell>
  );
}
