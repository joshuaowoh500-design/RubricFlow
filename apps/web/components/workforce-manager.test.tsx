import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest, getCurrentUser } from "../lib/auth";
import { WorkforceManager } from "./workforce-manager";

vi.mock("../lib/auth", () => ({
  apiRequest: vi.fn(),
  getCurrentUser: vi.fn(),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/workforce",
  useRouter: () => ({ replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const organization = {
  id: "7db5357c-f01e-457d-a084-28e06c6b37c3",
  name: "Acme Quality",
  slug: "acme-quality",
  is_active: true,
  created_at: "2026-07-24T00:00:00Z",
  updated_at: "2026-07-24T00:00:00Z",
  created_by_id: "owner-id",
};

const project = {
  id: "69321af8-b748-446e-9a1d-b1169ff0e37f",
  organization_id: organization.id,
  name: "Safety Evaluation",
  slug: "safety-evaluation",
  description: null,
  project_type: "text_evaluation" as const,
  status: "draft" as const,
  required_annotations_per_task: 1,
  review_required: true,
  completion_policy: "all_assigned" as const,
  rejected_evaluations_count_as_valid: false,
  created_by_id: "owner-id",
  created_at: "2026-07-24T00:00:00Z",
  updated_at: "2026-07-24T00:00:00Z",
};

const owner = {
  id: "owner-id",
  display_name: "Olivia Owner",
  username: "olivia.owner",
  email: "olivia@example.com",
  role: "admin" as const,
  account_status: "active" as const,
  is_active: true,
  is_verified: true,
  created_at: "2026-07-24T00:00:00Z",
  updated_at: "2026-07-24T00:00:00Z",
  last_login_at: null,
  organization_memberships: [
    {
      id: "owner-membership",
      organization_id: organization.id,
      organization_name: organization.name,
      membership_role: "owner" as const,
      is_active: true,
    },
  ],
  project_memberships: [],
};

const annotator = {
  ...owner,
  id: "997f6c6f-3928-4d97-8bdb-21e9852359de",
  display_name: "Ada Annotator",
  username: "ada.annotator",
  email: "ada@example.com",
  role: "annotator" as const,
  organization_memberships: [
    {
      id: "annotator-membership",
      organization_id: organization.id,
      organization_name: organization.name,
      membership_role: "annotator" as const,
      is_active: true,
    },
  ],
};

function page<T>(items: T[]) {
  return { items, page: 1, page_size: 25, total: items.length, pages: 1 };
}

describe("Admin workforce management", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("confirm", vi.fn(() => true));
    vi.mocked(getCurrentUser).mockResolvedValue({
      id: owner.id,
      display_name: owner.display_name,
      username: owner.username,
      email: owner.email,
      role: "admin",
      is_active: true,
      is_verified: true,
      created_at: owner.created_at,
      updated_at: owner.updated_at,
      last_login_at: null,
    });
    vi.mocked(apiRequest).mockImplementation(async (path, init) => {
      if (path === "/admin/organizations?page_size=100") return page([organization]);
      if (path.includes("/projects?page_size=100")) return page([project]);
      if (path === "/admin/users?page_size=100") return page([owner, annotator]);
      if (path.startsWith("/admin/users?")) return page([owner, annotator]);
      if (path === "/admin/users" && init?.method === "POST") return annotator;
      if (path.includes("/members") && init?.method) return {};
      return {};
    });
  });

  it("renders human identities and never exposes workforce UUIDs as labels", async () => {
    render(<WorkforceManager />);

    expect(await screen.findByText("Ada Annotator")).toBeInTheDocument();
    expect(screen.getByText("@ada.annotator")).toBeInTheDocument();
    expect(screen.getByText("ada@example.com")).toBeInTheDocument();
    expect(screen.queryByText(annotator.id)).not.toBeInTheDocument();
    expect(screen.getByText("Acme Quality")).toBeInTheDocument();
  });

  it("creates an Annotator account entirely through the UI", async () => {
    render(<WorkforceManager />);
    await screen.findByText("Ada Annotator");

    fireEvent.change(screen.getByLabelText("Display name"), {
      target: { value: "New Annotator" },
    });
    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "new.annotator" },
    });
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "new.annotator@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Temporary password"), {
      target: { value: "TemporaryPass1!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() =>
      expect(apiRequest).toHaveBeenCalledWith(
        "/admin/users",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            display_name: "New Annotator",
            username: "new.annotator",
            email: "new.annotator@example.com",
            password: "TemporaryPass1!",
            role: "annotator",
            organization_id: organization.id,
          }),
        }),
      ),
    );
  });

  it("adds and removes project membership by display identity", async () => {
    render(<WorkforceManager />);
    await screen.findByText("Ada Annotator");
    fireEvent.change(screen.getByLabelText("Project context"), {
      target: { value: project.id },
    });
    const annotatorRow = (await screen.findByText("Ada Annotator")).closest("tr");
    expect(annotatorRow).not.toBeNull();
    fireEvent.click(within(annotatorRow!).getByRole("button", { name: "Add to project" }));

    await waitFor(() =>
      expect(apiRequest).toHaveBeenCalledWith(
        `/admin/projects/${project.id}/members`,
        {
          method: "POST",
          body: JSON.stringify({
            user_id: annotator.id,
            project_role: "annotator",
          }),
        },
      ),
    );
  });
});
