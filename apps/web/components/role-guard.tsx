"use client";

import type { UserRole } from "@rubricflow/types";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import { ApiError, dashboardPathForRole, getCurrentUser } from "../lib/auth";
import { AuthenticatedIdleSession } from "./annotator-idle-session";

export function RoleGuard({ role, children }: { role?: UserRole; children: ReactNode }) {
  const router = useRouter();
  const [authenticatedRole, setAuthenticatedRole] = useState<UserRole | null>(null);

  useEffect(() => {
    let active = true;
    getCurrentUser()
      .then((user) => {
        if (!active) return;
        if (role && user.role !== role) {
          router.replace(dashboardPathForRole(user.role));
          return;
        }
        setAuthenticatedRole(user.role);
      })
      .catch((error: unknown) => {
        if (!active) return;
        const reason = error instanceof ApiError && error.status === 401 ? "?reason=expired" : "";
        router.replace(`/login${reason}`);
      });
    return () => {
      active = false;
    };
  }, [role, router]);

  if (authenticatedRole === null) {
    return (
      <main className="flex min-h-screen items-center justify-center">
        <p className="text-sm text-slate-400">Checking your session…</p>
      </main>
    );
  }
  return (
    <>
      <AuthenticatedIdleSession role={authenticatedRole} />
      {children}
    </>
  );
}
