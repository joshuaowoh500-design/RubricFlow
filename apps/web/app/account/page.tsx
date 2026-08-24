"use client";

import type { AuthenticatedUser } from "@rubricflow/types";
import { useEffect, useState } from "react";

import { DashboardShell } from "../../components/dashboard-shell";
import { ErrorState, LoadingState } from "../../components/request-state";
import { getCurrentUser } from "../../lib/auth";
import { roleLabel } from "../../lib/display";

export default function AccountPage() {
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getCurrentUser()
      .then(setUser)
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load your account."));
  }, []);

  if (!user) {
    return <main className="flex min-h-screen items-center justify-center px-6">{error ? <ErrorState message={error} /> : <LoadingState label="Loading your account…" />}</main>;
  }
  return (
    <DashboardShell breadcrumbs={[{ label: "Account" }]} role={user.role} title="Account">
      <section className="max-w-2xl rounded-xl border border-slate-800 bg-slate-900/50 p-5" id="settings">
        <h2 className="text-xl font-semibold">Profile and session</h2>
        <p className="mt-2 text-sm text-slate-400">Your access is managed by an administrator. Use the navigation above to return to your role-specific work.</p>
        <dl className="mt-6 grid gap-4 text-sm sm:grid-cols-2">
          <div><dt className="text-slate-400">Display name</dt><dd className="mt-1 font-medium">{user.display_name}</dd></div>
          <div><dt className="text-slate-400">Username</dt><dd className="mt-1 font-medium">@{user.username}</dd></div>
          <div><dt className="text-slate-400">Email</dt><dd className="mt-1 font-medium">{user.email}</dd></div>
          <div><dt className="text-slate-400">Role</dt><dd className="mt-1 font-medium">{roleLabel(user.role)}</dd></div>
        </dl>
      </section>
    </DashboardShell>
  );
}
