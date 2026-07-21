import { DashboardShell } from "../../components/dashboard-shell";

export default function AdminDashboard() {
  return (
    <DashboardShell title="Admin dashboard">
      <h2 className="text-2xl font-semibold">Administration</h2>
      <p className="mt-3 max-w-2xl text-slate-400">
        Account administration starts here. Annotation, review, and dataset features are reserved for later phases.
      </p>
    </DashboardShell>
  );
}
