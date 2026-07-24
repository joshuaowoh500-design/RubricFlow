"use client";

import type { Organization, Page } from "@rubricflow/types";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { DashboardShell } from "../../../components/dashboard-shell";
import { OrganizationSelector } from "../../../components/organization-selector";
import { ErrorState, LoadingState } from "../../../components/request-state";
import { apiRequest } from "../../../lib/auth";

export default function OrganizationsPage() {
  const router = useRouter();
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");

  useEffect(() => {
    apiRequest<Page<Organization>>("/admin/organizations")
      .then((result) => setOrganizations(result.items))
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to load organizations."))
      .finally(() => setLoading(false));
  }, []);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (name.trim().length < 2 || !/^[a-z0-9][a-z0-9-]+[a-z0-9]$/.test(slug)) {
      setError("Enter an organization name and a lowercase hyphenated slug.");
      return;
    }
    try {
      const organization = await apiRequest<Organization>("/admin/organizations", {
        method: "POST",
        body: JSON.stringify({ name, slug }),
      });
      setOrganizations([...organizations, organization]);
      setName("");
      setSlug("");
      setError("");
      router.push(`/admin/organizations/${organization.id}/projects`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to create organization.");
    }
  }

  return (
    <DashboardShell title="Organizations">
      <div className="grid gap-8 lg:grid-cols-[1fr_22rem]">
        <section>
          <h2 className="text-2xl font-semibold">Choose a workspace</h2>
          <p className="mt-2 text-slate-400">Only organizations where you are an owner or admin are shown.</p>
          <div className="mt-6">
            {loading ? <LoadingState /> : <OrganizationSelector organizations={organizations} value="" onChange={(id) => router.push(`/admin/organizations/${id}/projects`)} />}
          </div>
        </section>
        <form className="grid gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5" onSubmit={create}>
          <h3 className="font-semibold">Create organization</h3>
          <input aria-label="Organization name" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="Organization name" value={name} onChange={(event) => setName(event.target.value)} />
          <input aria-label="Organization slug" className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2" placeholder="organization-slug" value={slug} onChange={(event) => setSlug(event.target.value.toLowerCase())} />
          <button className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950">Create</button>
        </form>
      </div>
      {error ? <div className="mt-6"><ErrorState message={error} /></div> : null}
    </DashboardShell>
  );
}
