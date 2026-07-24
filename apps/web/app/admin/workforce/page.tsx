import Link from "next/link";

import { DashboardShell } from "../../../components/dashboard-shell";
import { WorkforceManager } from "../../../components/workforce-manager";

export default function WorkforcePage() {
  return (
    <DashboardShell title="Workforce management">
      <div className="mb-8 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold">People and memberships</h2>
          <p className="mt-2 max-w-3xl text-slate-400">
            Create and manage Annotators, Reviewers, and Organization Admins without
            exposing internal identifiers.
          </p>
        </div>
        <Link
          className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-semibold text-slate-200"
          href="/admin"
        >
          Back to dashboard
        </Link>
      </div>
      <WorkforceManager />
    </DashboardShell>
  );
}
