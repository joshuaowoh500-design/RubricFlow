"use client";

import type {
  AuthenticatedUser,
  MembershipRole,
  Organization,
  Page,
  Project,
  ProjectMembershipRole,
  UserRole,
  WorkforceUser,
} from "@rubricflow/types";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { apiRequest, getCurrentUser } from "../lib/auth";
import { EmptyState, ErrorState, LoadingState } from "./request-state";
import { allowedValue, positiveInt, replaceListQuery } from "../lib/list-state";

const accountRoles: UserRole[] = ["annotator", "reviewer", "admin"];

function roleLabel(role: string) {
  return role === "admin" ? "Organization Admin" : role[0].toUpperCase() + role.slice(1);
}

function compatibleOrganizationRole(role: UserRole): MembershipRole {
  return role === "admin" ? "admin" : role;
}

function compatibleProjectRole(role: UserRole): ProjectMembershipRole {
  return role === "admin" ? "admin" : role;
}

async function loadAllPages<T>(path: string): Promise<T[]> {
  const separator = path.includes("?") ? "&" : "?";
  const first = await apiRequest<Page<T>>(`${path}${separator}page_size=100`);
  if (first.pages <= 1) return first.items;
  const remaining = await Promise.all(
    Array.from({ length: first.pages - 1 }, (_, index) =>
      apiRequest<Page<T>>(`${path}${separator}page_size=100&page=${index + 2}`),
    ),
  );
  return [first, ...remaining].flatMap((result) => result.items);
}

export function WorkforceManager({
  initialOrganizationId = "",
  initialProjectId = "",
}: {
  initialOrganizationId?: string;
  initialProjectId?: string;
}) {
  const router = useRouter(); const pathname = usePathname(); const query = useSearchParams();
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [users, setUsers] = useState<WorkforceUser[]>([]);
  const [availableUsers, setAvailableUsers] = useState<WorkforceUser[]>([]);
  const [currentUser, setCurrentUser] = useState<AuthenticatedUser | null>(null);
  const [search, setSearch] = useState(query.get("search") ?? "");
  const [roleFilter, setRoleFilter] = useState(() => allowedValue(query.get("role"), ["","admin","annotator","reviewer"] as const, ""));
  const [statusFilter, setStatusFilter] = useState(() => allowedValue(query.get("status"), ["","active","inactive"] as const, ""));
  const [page, setPage] = useState(() => positiveInt(query.get("page"), 1));
  const [pages, setPages] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [editingId, setEditingId] = useState("");
  const [editName, setEditName] = useState("");
  const [editUsername, setEditUsername] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("annotator");
  const [existingUserId, setExistingUserId] = useState("");
  const [existingRole, setExistingRole] = useState<MembershipRole>("annotator");
  const queryString = query.toString();

  const selectedOrganization = organizations.find((item) => item.id === organizationId);
  const actorMembership = currentUser
    ? availableUsers
        .find((user) => user.id === currentUser.id)
        ?.organization_memberships.find(
          (membership) => membership.organization_id === organizationId && membership.is_active,
        )
    : undefined;
  const actorIsOwner = actorMembership?.membership_role === "owner";

  const loadDirectory = useCallback(
    async (requestedPage = 1) => {
      if (!organizationId) return;
      setLoading(true);
      setError("");
      const params = new URLSearchParams({
        organization_id: organizationId,
        page: String(requestedPage),
        page_size: "25",
      });
      if (search.trim()) params.set("search", search.trim());
      if (roleFilter) params.set("role", roleFilter);
      if (statusFilter) params.set("status", statusFilter);
      try {
        const result = await apiRequest<Page<WorkforceUser>>(`/admin/users?${params}`);
        if (result.pages && requestedPage > result.pages) { setPage(result.pages); return; }
        if (!result.pages && requestedPage > 1) { setPage(1); return; }
        setUsers(result.items);
        setPage(result.page);
        setPages(result.pages);
        setTotal(result.total);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Unable to load the workforce.");
      } finally {
        setLoading(false);
      }
    },
    [organizationId, roleFilter, search, statusFilter],
  );

  const loadContext = useCallback(async () => {
    if (!organizationId) return;
    try {
      const [projectItems, userItems] = await Promise.all([
        loadAllPages<Project>(`/admin/organizations/${organizationId}/projects`),
        loadAllPages<WorkforceUser>("/admin/users"),
      ]);
      setProjects(projectItems);
      setAvailableUsers(userItems);
      setProjectId((current) =>
        current && projectItems.some((project) => project.id === current)
          ? current
          : projectItems.some((project) => project.id === initialProjectId)
            ? initialProjectId
            : "",
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load workforce context.");
    }
  }, [initialProjectId, organizationId]);

  useEffect(() => {
    Promise.all([
      loadAllPages<Organization>("/admin/organizations"),
      getCurrentUser(),
    ])
      .then(([organizationItems, user]) => {
        setOrganizations(organizationItems);
        setCurrentUser(user);
        setOrganizationId((current) =>
          current ||
          organizationItems.find((item) => item.id === initialOrganizationId)?.id ||
          organizationItems[0]?.id ||
          "",
        );
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : "Unable to open workforce management."),
      )
      .finally(() => setLoading(false));
  }, [initialOrganizationId]);

  useEffect(() => {
    if (!organizationId) return;
    const timer = globalThis.setTimeout(() => {
      void Promise.all([loadDirectory(1), loadContext()]);
    }, 0);
    return () => globalThis.clearTimeout(timer);
  }, [organizationId, loadContext, loadDirectory]);

  useEffect(() => {
    router.replace(replaceListQuery(pathname, new URLSearchParams(globalThis.location.search), {
      organization_id: organizationId, project_id: projectId, page, search,
      role: roleFilter, status: statusFilter,
    }));
  }, [organizationId, page, pathname, projectId, roleFilter, router, search, statusFilter]);

  useEffect(() => {
    const timer = globalThis.setTimeout(() => { const current = new URLSearchParams(queryString); setPage(positiveInt(current.get("page"), 1)); setSearch(current.get("search") ?? ""); setRoleFilter(allowedValue(current.get("role"), ["", "admin", "annotator", "reviewer"] as const, "")); setStatusFilter(allowedValue(current.get("status"), ["", "active", "inactive"] as const, "")); }, 0);
    return () => globalThis.clearTimeout(timer);
  }, [queryString]);

  const usersOutsideOrganization = useMemo(
    () =>
      availableUsers.filter(
        (user) =>
          !user.organization_memberships.some(
            (membership) =>
              membership.organization_id === organizationId && membership.is_active,
          ) && user.account_status !== "removed",
      ),
    [availableUsers, organizationId],
  );

  async function mutate(action: () => Promise<unknown>, message: string) {
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      await action();
      setSuccess(message);
      await Promise.all([loadDirectory(page), loadContext()]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The workforce change failed.");
    } finally {
      setSaving(false);
    }
  }

  async function createUser(event: FormEvent) {
    event.preventDefault();
    if (!organizationId || displayName.trim().length < 2 || !username || !email || !password) {
      setError("Complete every account field before creating the user.");
      return;
    }
    await mutate(
      () =>
        apiRequest("/admin/users", {
          method: "POST",
          body: JSON.stringify({
            display_name: displayName,
            username,
            email,
            password,
            role: newRole,
            organization_id: organizationId,
          }),
        }),
      `${roleLabel(newRole)} account created.`,
    );
    setDisplayName("");
    setUsername("");
    setEmail("");
    setPassword("");
  }

  async function addExistingUser(event: FormEvent) {
    event.preventDefault();
    if (!existingUserId || !organizationId) return;
    await mutate(
      () =>
        apiRequest(`/admin/organizations/${organizationId}/members`, {
          method: "POST",
          body: JSON.stringify({
            user_id: existingUserId,
            membership_role: existingRole,
          }),
        }),
      "Organization membership added.",
    );
    setExistingUserId("");
  }

  function beginEdit(user: WorkforceUser) {
    setEditingId(user.id);
    setEditName(user.display_name);
    setEditUsername(user.username);
    setEditEmail(user.email);
  }

  async function saveEdit(user: WorkforceUser) {
    await mutate(
      () =>
        apiRequest(`/admin/users/${user.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            display_name: editName,
            username: editUsername,
            email: editEmail,
          }),
        }),
      "User information updated.",
    );
    setEditingId("");
  }

  async function changeAccountRole(user: WorkforceUser, role: UserRole) {
    if (
      !globalThis.confirm(
        `Change ${user.display_name}'s account role to ${roleLabel(role)}? Active work can prevent this change.`,
      )
    ) {
      return;
    }
    await mutate(
      () =>
        apiRequest(`/admin/users/${user.id}/role`, {
          method: "PATCH",
          body: JSON.stringify({ role }),
        }),
      "Account role updated.",
    );
  }

  async function changeOrganizationRole(user: WorkforceUser, role: MembershipRole) {
    await mutate(
      () =>
        apiRequest(`/admin/organizations/${organizationId}/members/${user.id}`, {
          method: "PATCH",
          body: JSON.stringify({ membership_role: role }),
        }),
      "Organization role updated.",
    );
  }

  async function toggleStatus(user: WorkforceUser) {
    const nextActive = !user.is_active;
    if (
      !globalThis.confirm(
        `${nextActive ? "Activate" : "Deactivate"} ${user.display_name}? ${
          nextActive ? "" : "Active work will be cancelled safely."
        }`,
      )
    ) {
      return;
    }
    await mutate(
      () =>
        apiRequest(`/admin/users/${user.id}/status`, {
          method: "PATCH",
          body: JSON.stringify({ is_active: nextActive }),
        }),
      `Account ${nextActive ? "activated" : "deactivated"}.`,
    );
  }

  async function removeUser(user: WorkforceUser) {
    if (
      !globalThis.confirm(
        `Remove ${user.display_name}? The account must already be deactivated and cannot have active work.`,
      )
    ) {
      return;
    }
    await mutate(
      () => apiRequest(`/admin/users/${user.id}`, { method: "DELETE" }),
      "User removed from the workforce.",
    );
  }

  async function removeOrganizationMembership(user: WorkforceUser) {
    if (
      !globalThis.confirm(
        `Remove ${user.display_name} from ${selectedOrganization?.name ?? "this organization"}?`,
      )
    ) {
      return;
    }
    await mutate(
      () =>
        apiRequest(`/admin/organizations/${organizationId}/members/${user.id}`, {
          method: "DELETE",
        }),
      "Organization membership removed.",
    );
  }

  async function addProjectMembership(user: WorkforceUser) {
    if (!projectId) return;
    await mutate(
      () =>
        apiRequest(`/admin/projects/${projectId}/members`, {
          method: "POST",
          body: JSON.stringify({
            user_id: user.id,
            project_role: compatibleProjectRole(user.role),
          }),
        }),
      "Project membership added.",
    );
  }

  async function removeProjectMembership(user: WorkforceUser) {
    if (!projectId) return;
    const project = projects.find((item) => item.id === projectId);
    if (
      !globalThis.confirm(
        `Remove ${user.display_name} from ${project?.name ?? "this project"}? Active work must be resolved first.`,
      )
    ) {
      return;
    }
    await mutate(
      () =>
        apiRequest(`/admin/projects/${projectId}/members/${user.id}`, {
          method: "DELETE",
        }),
      "Project membership removed.",
    );
  }

  if (loading && !organizations.length) return <LoadingState />;
  if (!organizations.length) {
    return (
      <EmptyState
        title="Create an organization first"
        detail="Workforce accounts and memberships are managed within an organization."
      />
    );
  }

  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <div className="grid gap-4 lg:grid-cols-[1fr_1fr_auto] lg:items-end">
          <label className="text-sm text-slate-300">
            Organization
            <select
              aria-label="Workforce organization"
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setOrganizationId(event.target.value)}
              value={organizationId}
            >
              {organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm text-slate-300">
            Project context
            <select
              aria-label="Project context"
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setProjectId(event.target.value)}
              value={projectId}
            >
              <option value="">All organization projects</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          <button
            className="rounded-lg border border-sky-700 px-4 py-2 text-sm font-semibold text-sky-200"
            onClick={() => void Promise.all([loadDirectory(page), loadContext()])}
            type="button"
          >
            Refresh
          </button>
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-2">
        <form
          className="grid gap-4 rounded-2xl border border-slate-800 bg-slate-900/60 p-5"
          onSubmit={createUser}
        >
          <div>
            <h2 className="text-lg font-semibold">Create workforce account</h2>
            <p className="mt-1 text-sm text-slate-400">
              The account is added to {selectedOrganization?.name}.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              aria-label="Display name"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setDisplayName(event.target.value)}
              placeholder="Display name"
              value={displayName}
            />
            <input
              aria-label="Username"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setUsername(event.target.value.toLowerCase())}
              placeholder="username"
              value={username}
            />
            <input
              aria-label="Email address"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setEmail(event.target.value)}
              placeholder="name@example.com"
              type="email"
              value={email}
            />
            <input
              aria-label="Temporary password"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              minLength={12}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Temporary password"
              type="password"
              value={password}
            />
          </div>
          <label className="text-sm text-slate-300">
            Account role
            <select
              aria-label="New account role"
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setNewRole(event.target.value as UserRole)}
              value={newRole}
            >
              {accountRoles.map((role) => (
                <option key={role} value={role}>
                  {roleLabel(role)}
                </option>
              ))}
            </select>
          </label>
          <button
            className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
            disabled={saving}
          >
            {saving ? "Saving…" : "Create account"}
          </button>
        </form>

        <form
          className="grid content-start gap-4 rounded-2xl border border-slate-800 bg-slate-900/60 p-5"
          onSubmit={addExistingUser}
        >
          <div>
            <h2 className="text-lg font-semibold">Add an existing user</h2>
            <p className="mt-1 text-sm text-slate-400">
              Reuse an account from another organization you manage.
            </p>
          </div>
          <select
            aria-label="Existing user"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) => {
              const user = availableUsers.find((item) => item.id === event.target.value);
              setExistingUserId(event.target.value);
              if (user) setExistingRole(compatibleOrganizationRole(user.role));
            }}
            value={existingUserId}
          >
            <option value="">Select a user</option>
            {usersOutsideOrganization.map((user) => (
              <option key={user.id} value={user.id}>
                {user.display_name} · @{user.username} · {user.email}
              </option>
            ))}
          </select>
          <select
            aria-label="Existing user organization role"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) => setExistingRole(event.target.value as MembershipRole)}
            value={existingRole}
          >
            <option value={existingRole}>{roleLabel(existingRole)}</option>
            {actorIsOwner &&
            availableUsers.find((user) => user.id === existingUserId)?.role === "admin" ? (
              <option value="owner">Owner</option>
            ) : null}
          </select>
          <button
            className="rounded-lg border border-sky-600 px-4 py-2 font-semibold text-sky-200 disabled:opacity-50"
            disabled={!existingUserId || saving}
          >
            Add membership
          </button>
        </form>
      </div>

      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-xl font-semibold">Workforce directory</h2>
            <p className="mt-1 text-sm text-slate-400">
              {total} user{total === 1 ? "" : "s"} in {selectedOrganization?.name}
            </p>
          </div>
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void loadDirectory(1);
            }}
          >
            <input
              aria-label="Search users"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search name, username, email"
              value={search}
            />
            <select
              aria-label="Filter by role"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setRoleFilter(event.target.value as typeof roleFilter)}
              value={roleFilter}
            >
              <option value="">All roles</option>
              {accountRoles.map((role) => (
                <option key={role} value={role}>
                  {roleLabel(role)}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by account status"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => setStatusFilter(event.target.value as typeof statusFilter)}
              value={statusFilter}
            >
              <option value="">All statuses</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
            <button className="rounded-lg bg-slate-800 px-4 py-2 font-semibold">Apply</button>
          </form>
        </div>

        {error ? <ErrorState message={error} /> : null}
        {success ? (
          <p
            className="rounded-lg border border-emerald-800 bg-emerald-950/50 px-4 py-3 text-sm text-emerald-200"
            role="status"
          >
            {success}
          </p>
        ) : null}
        {loading ? <LoadingState /> : null}
        {!loading && !users.length ? (
          <EmptyState title="No workforce users found" detail="Create an account or change the filters." />
        ) : null}
        {users.length ? (
          <div className="overflow-x-auto rounded-2xl border border-slate-800">
            <table className="min-w-full divide-y divide-slate-800 text-left text-sm">
              <thead className="bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-4 py-3">Identity</th>
                  <th className="px-4 py-3">Account</th>
                  <th className="px-4 py-3">Organization role</th>
                  <th className="px-4 py-3">Project role</th>
                  <th className="px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-950/50">
                {users.map((user) => {
                  const organizationMembership = user.organization_memberships.find(
                    (membership) =>
                      membership.organization_id === organizationId && membership.is_active,
                  );
                  const projectMembership = user.project_memberships.find(
                    (membership) => membership.project_id === projectId && membership.is_active,
                  );
                  const organizationRoleOptions: MembershipRole[] =
                    user.role === "admin" && actorIsOwner ? ["admin", "owner"] : [compatibleOrganizationRole(user.role)];
                  return (
                    <tr key={user.id}>
                      <td className="min-w-64 px-4 py-4 align-top">
                        {editingId === user.id ? (
                          <div className="grid gap-2">
                            <input
                              aria-label={`Display name for ${user.username}`}
                              className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
                              onChange={(event) => setEditName(event.target.value)}
                              value={editName}
                            />
                            <input
                              aria-label={`Username for ${user.display_name}`}
                              className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
                              onChange={(event) => setEditUsername(event.target.value)}
                              value={editUsername}
                            />
                            <input
                              aria-label={`Email for ${user.display_name}`}
                              className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
                              onChange={(event) => setEditEmail(event.target.value)}
                              value={editEmail}
                            />
                            <div className="flex gap-2">
                              <button
                                className="rounded bg-sky-500 px-2 py-1 font-semibold text-slate-950"
                                onClick={() => void saveEdit(user)}
                                type="button"
                              >
                                Save
                              </button>
                              <button
                                className="rounded bg-slate-800 px-2 py-1"
                                onClick={() => setEditingId("")}
                                type="button"
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        ) : (
                          <>
                            <p className="font-semibold text-slate-100">{user.display_name}</p>
                            <p className="mt-1 text-slate-300">@{user.username}</p>
                            <p className="mt-1 text-slate-400">{user.email}</p>
                          </>
                        )}
                      </td>
                      <td className="min-w-48 px-4 py-4 align-top">
                        <select
                          aria-label={`Account role for ${user.display_name}`}
                          className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1"
                          disabled={saving || user.id === currentUser?.id}
                          onChange={(event) =>
                            void changeAccountRole(user, event.target.value as UserRole)
                          }
                          value={user.role}
                        >
                          {accountRoles.map((role) => (
                            <option key={role} value={role}>
                              {roleLabel(role)}
                            </option>
                          ))}
                        </select>
                        <span
                          className={`mt-2 inline-flex rounded-full px-2 py-1 text-xs font-semibold ${
                            user.is_active
                              ? "bg-emerald-950 text-emerald-300"
                              : "bg-amber-950 text-amber-300"
                          }`}
                        >
                          {user.is_active ? "Active" : "Inactive"}
                        </span>
                      </td>
                      <td className="min-w-48 px-4 py-4 align-top">
                        <select
                          aria-label={`Organization role for ${user.display_name}`}
                          className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1"
                          disabled={saving || !organizationMembership}
                          onChange={(event) =>
                            void changeOrganizationRole(
                              user,
                              event.target.value as MembershipRole,
                            )
                          }
                          value={organizationMembership?.membership_role ?? ""}
                        >
                          {organizationRoleOptions.map((role) => (
                            <option key={role} value={role}>
                              {roleLabel(role)}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="min-w-48 px-4 py-4 align-top">
                        {!projectId ? (
                          <span className="text-slate-500">Select a project</span>
                        ) : projectMembership ? (
                          <div className="space-y-2">
                            <p className="font-medium">{roleLabel(projectMembership.project_role)}</p>
                            <button
                              className="text-xs font-semibold text-rose-300"
                              onClick={() => void removeProjectMembership(user)}
                              type="button"
                            >
                              Remove from project
                            </button>
                          </div>
                        ) : (
                          <button
                            className="rounded border border-slate-700 px-2 py-1 text-xs font-semibold"
                            disabled={!user.is_active || saving}
                            onClick={() => void addProjectMembership(user)}
                            type="button"
                          >
                            Add to project
                          </button>
                        )}
                      </td>
                      <td className="min-w-52 px-4 py-4 align-top">
                        <div className="flex flex-wrap gap-2">
                          <button
                            className="rounded bg-slate-800 px-2 py-1 text-xs font-semibold"
                            onClick={() => beginEdit(user)}
                            type="button"
                          >
                            Edit
                          </button>
                          <button
                            className="rounded bg-slate-800 px-2 py-1 text-xs font-semibold"
                            disabled={user.id === currentUser?.id}
                            onClick={() => void toggleStatus(user)}
                            type="button"
                          >
                            {user.is_active ? "Deactivate" : "Activate"}
                          </button>
                          <button
                            className="rounded bg-rose-950 px-2 py-1 text-xs font-semibold text-rose-200"
                            disabled={user.id === currentUser?.id || user.is_active}
                            onClick={() => void removeUser(user)}
                            type="button"
                          >
                            Remove user
                          </button>
                          <button
                            className="rounded px-2 py-1 text-xs font-semibold text-rose-300"
                            disabled={user.id === currentUser?.id}
                            onClick={() => void removeOrganizationMembership(user)}
                            type="button"
                          >
                            Remove membership
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}

        <div className="flex items-center justify-between">
          <button
            className="rounded-lg border border-slate-700 px-3 py-2 text-sm disabled:opacity-40"
            disabled={page <= 1 || loading}
            onClick={() => void loadDirectory(page - 1)}
            type="button"
          >
            Previous
          </button>
          <span className="text-sm text-slate-400">
            Page {pages ? page : 0} of {pages}
          </span>
          <button
            className="rounded-lg border border-slate-700 px-3 py-2 text-sm disabled:opacity-40"
            disabled={page >= pages || loading}
            onClick={() => void loadDirectory(page + 1)}
            type="button"
          >
            Next
          </button>
        </div>
      </section>
    </div>
  );
}
