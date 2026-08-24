export function PaginationControls({
  page,
  pages,
  total,
  loading,
  onPage,
}: {
  page: number;
  pages: number;
  total: number;
  loading: boolean;
  onPage: (page: number) => void;
}) {
  const displayPage = pages ? Math.min(page, pages) : 0;
  return <nav aria-label="Pagination" className="flex items-center justify-between gap-3 text-sm">
    <button className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40" disabled={loading || displayPage <= 1} onClick={() => onPage(displayPage - 1)} type="button">Previous</button>
    <span>Page {displayPage} of {pages} · {total} total</span>
    <button className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40" disabled={loading || !pages || displayPage >= pages} onClick={() => onPage(displayPage + 1)} type="button">Next</button>
  </nav>;
}
