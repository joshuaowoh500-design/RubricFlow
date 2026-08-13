"use client";

import type { Organization, Page, UserRole } from "@rubricflow/types";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import { apiRequest } from "../lib/auth";
import { LogoutButton } from "./logout-button";

export type Breadcrumb = { label: string; href?: string };
export type NavigationContext = {
  organization?: { id: string; name?: string };
  project?: { id: string; name: string };
};

const roleLabels: Record<UserRole, string> = {
  admin: "Administration",
  annotator: "Annotation",
  reviewer: "Review",
};

const primaryItems: Record<UserRole, Array<{ label: string; href: string; match: string }>> = {
  admin: [
    { label: "Home", href: "/admin", match: "/admin" },
    { label: "Organizations", href: "/admin/organizations", match: "/admin/organizations" },
    { label: "Workforce", href: "/admin/workforce", match: "/admin/workforce" },
    { label: "Account", href: "/account", match: "/account" },
  ],
  annotator: [
    { label: "Task queue", href: "/annotator", match: "/annotator" },
    { label: "Account", href: "/account", match: "/account" },
  ],
  reviewer: [
    { label: "Review queue", href: "/reviewer", match: "/reviewer" },
    { label: "Account", href: "/account", match: "/account" },
  ],
};

function inferredRole(pathname: string): UserRole {
  if (pathname.startsWith("/annotator")) return "annotator";
  if (pathname.startsWith("/reviewer")) return "reviewer";
  return "admin";
}

function defaultBreadcrumbs(pathname: string): Breadcrumb[] {
  if (pathname === "/admin/organizations") return [{ label: "Home", href: "/admin" }, { label: "Organizations" }];
  if (/^\/admin\/organizations\/[^/]+\/projects$/.test(pathname)) return [{ label: "Home", href: "/admin" }, { label: "Organizations", href: "/admin/organizations" }, { label: "Organization" }, { label: "Projects" }];
  if (pathname === "/annotator") return [{ label: "Task queue" }];
  if (pathname.startsWith("/annotator/assignments/")) return [{ label: "Task queue", href: "/annotator" }, { label: "Current task" }];
  if (pathname === "/reviewer") return [{ label: "Review queue" }];
  return [];
}

function isCurrent(pathname: string, match: string): boolean {
  if (match === "/admin" || match === "/annotator" || match === "/reviewer") {
    return pathname === match || pathname.startsWith(`${match}/`) &&
      !["/admin/organizations", "/admin/workforce"].some((item) => pathname.startsWith(item));
  }
  return pathname === match || pathname.startsWith(`${match}/`);
}

async function findOrganizationName(organizationId: string): Promise<string | null> {
  let page = 1;
  let pages = 1;
  do {
    const result = await apiRequest<Page<Organization>>(
      `/admin/organizations?page=${page}&page_size=100`,
    );
    const organization = result.items.find((item) => item.id === organizationId);
    if (organization) return organization.name;
    pages = result.pages;
    page += 1;
  } while (page <= pages);
  return null;
}

export function DashboardShell({
  title,
  children,
  breadcrumbs = [],
  context,
  role,
}: {
  title: string;
  children: ReactNode;
  breadcrumbs?: Breadcrumb[];
  context?: NavigationContext;
  role?: UserRole;
}) {
  const pathname = usePathname();
  const currentRole = role ?? inferredRole(pathname);
  const organizationPathId = pathname.match(/^\/admin\/organizations\/([^/]+)\/projects$/)?.[1];
  const resolvedContext = context ?? (organizationPathId ? { organization: { id: organizationPathId } } : undefined);
  const visibleBreadcrumbs = breadcrumbs.length ? breadcrumbs : defaultBreadcrumbs(pathname);
  const organizationId = resolvedContext?.organization?.id;
  const explicitOrganizationName = resolvedContext?.organization?.name;
  const [loadedOrganization, setLoadedOrganization] = useState<{ id: string; name: string } | null>(null);
  const organizationName = explicitOrganizationName ?? (loadedOrganization && loadedOrganization.id === organizationId ? loadedOrganization.name : "");

  useEffect(() => {
    if (!organizationId || explicitOrganizationName) return;
    let active = true;
    findOrganizationName(organizationId)
      .then((name) => {
        if (active) setLoadedOrganization({ id: organizationId, name: name ?? "Organization workspace" });
      })
      .catch(() => {
        if (active) setLoadedOrganization({ id: organizationId, name: "Organization workspace" });
      });
    return () => {
      active = false;
    };
  }, [explicitOrganizationName, organizationId]);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-50">
      <a className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:m-3 focus:rounded focus:bg-sky-400 focus:px-3 focus:py-2 focus:text-slate-950" href="#main-content">
        Skip to main content
      </a>
      <header className="border-b border-slate-800 bg-slate-950/95">
        <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="min-w-0">
            <Link className="text-xs font-semibold uppercase tracking-[0.25em] text-sky-400 hover:text-sky-300" href={currentRole === "admin" ? "/admin" : `/${currentRole}`}>
              RubricFlow Enterprise
            </Link>
            <p className="mt-1 text-xs text-slate-400">{roleLabels[currentRole]}</p>
            <h1 className="mt-1 truncate text-xl font-semibold">{title}</h1>
          </div>
          <LogoutButton />
        </div>
        <nav aria-label="Primary navigation" className="mx-auto max-w-screen-2xl overflow-x-auto px-4 sm:px-6">
          <ul className="flex min-w-max gap-1 pb-3">
            {primaryItems[currentRole].map((item) => {
              const current = isCurrent(pathname, item.match);
              const href = item.href === "/admin/workforce" && organizationId
                ? `/admin/workforce?organization_id=${organizationId}${resolvedContext?.project?.id ? `&project_id=${resolvedContext.project.id}` : ""}`
                : item.href;
              return (
                <li key={item.href}>
                  <Link aria-current={current ? "page" : undefined} className={`inline-flex rounded-lg px-3 py-2 text-sm font-medium ${current ? "bg-sky-500 text-slate-950" : "text-slate-300 hover:bg-slate-900 hover:text-white"}`} href={href}>
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        {resolvedContext?.organization || resolvedContext?.project ? (
          <div className="border-t border-slate-800 bg-slate-900/60">
            <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 text-sm sm:px-6">
              {resolvedContext.organization ? <p><span className="text-slate-400">Organization</span> <Link className="ml-2 font-semibold hover:text-sky-300 hover:underline" href={`/admin/organizations/${resolvedContext.organization.id}/projects`}>{organizationName || "Loading organization…"}</Link></p> : null}
              {resolvedContext.project ? <p><span className="text-slate-400">Project</span> <Link className="ml-2 font-semibold hover:text-sky-300 hover:underline" href={`/admin/projects/${resolvedContext.project.id}`}>{resolvedContext.project.name}</Link></p> : null}
            </div>
          </div>
        ) : null}
      </header>
      <main className="mx-auto max-w-screen-2xl px-4 py-6 sm:px-6 sm:py-8" id="main-content">
        {visibleBreadcrumbs.length ? (
          <nav aria-label="Breadcrumb" className="mb-6 overflow-x-auto text-sm text-slate-400">
            <ol className="flex min-w-max items-center gap-2">
              {visibleBreadcrumbs.map((item, index) => (
                <li className="flex items-center gap-2" key={`${item.label}-${index}`}>
                  {index ? <span aria-hidden="true">/</span> : null}
                  {item.href ? <Link className="hover:text-sky-300 hover:underline" href={item.href}>{item.label === "Organization" ? organizationName || "Organization" : item.label === "Project" ? resolvedContext?.project?.name || "Project" : item.label}</Link> : <span aria-current="page" className="text-slate-200">{item.label === "Organization" ? organizationName || "Organization" : item.label === "Project" ? resolvedContext?.project?.name || "Project" : item.label}</span>}
                </li>
              ))}
            </ol>
          </nav>
        ) : null}
        {children}
      </main>
    </div>
  );
}
