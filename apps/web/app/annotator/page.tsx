import { DashboardShell } from "../../components/dashboard-shell";

export default function AnnotatorDashboard() {
  return (
    <DashboardShell title="Annotator dashboard">
      <h2 className="text-2xl font-semibold">Welcome to RubricFlow</h2>
      <p className="mt-3 max-w-2xl text-slate-400">
        Your secure annotator workspace is ready. Annotation tasks will be introduced in a later phase.
      </p>
    </DashboardShell>
  );
}
