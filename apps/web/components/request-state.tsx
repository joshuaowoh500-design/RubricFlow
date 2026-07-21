export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return <p className="rounded-xl border border-slate-800 bg-slate-900/60 p-6 text-slate-400">{label}</p>;
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-8 text-center">
      <h3 className="font-semibold text-slate-200">{title}</h3>
      <p className="mt-2 text-sm text-slate-400">{detail}</p>
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-lg border border-rose-900 bg-rose-950/40 p-4 text-sm text-rose-200">
      {message}
    </p>
  );
}

export function PermissionDenied() {
  return <ErrorState message="You do not have permission to view this organization resource." />;
}
