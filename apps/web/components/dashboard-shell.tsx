import type { ReactNode } from "react";

import { LogoutButton } from "./logout-button";

export function DashboardShell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-50">
      <header className="border-b border-slate-800">
        <div className="mx-auto flex max-w-screen-2xl items-center justify-between px-6 py-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.25em] text-sky-400">
              RubricFlow Enterprise
            </p>
            <h1 className="mt-1 text-xl font-semibold">{title}</h1>
          </div>
          <LogoutButton />
        </div>
      </header>
      <main className="mx-auto max-w-screen-2xl px-6 py-8">{children}</main>
    </div>
  );
}
