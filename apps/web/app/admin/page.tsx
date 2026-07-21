import { DashboardShell } from "../../components/dashboard-shell";
import Link from "next/link";

export default function AdminDashboard() {
  return (
    <DashboardShell title="Admin dashboard">
      <h2 className="text-2xl font-semibold">Administration</h2>
      <p className="mt-3 max-w-2xl text-slate-400">
        Manage organization-scoped projects, rubrics, task inventory, and assignments.
      </p>
      <Link className="mt-6 inline-flex rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950" href="/admin/organizations">
        Open organizations
      </Link>
    </DashboardShell>
  );
}
