import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getCurrentUser } from "../lib/auth";
import { RoleGuard } from "./role-guard";

const replace = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
}));

vi.mock("../lib/auth", async () => {
  const actual = await vi.importActual<typeof import("../lib/auth")>("../lib/auth");
  return { ...actual, getCurrentUser: vi.fn() };
});

function authenticatedUser(role: "admin" | "annotator" | "reviewer") {
  return {
    id: `${role}-id`,
    display_name: role,
    email: `${role}@example.com`,
    username: role,
    role,
    is_active: true,
    is_verified: true,
    created_at: "2026-07-24T00:00:00Z",
    updated_at: "2026-07-24T00:00:00Z",
    last_login_at: null,
  };
}

describe("Admin page role enforcement", () => {
  beforeEach(() => {
    replace.mockReset();
  });

  it.each([
    ["annotator", "/annotator"],
    ["reviewer", "/reviewer"],
  ] as const)("redirects %s users away from Admin pages", async (role, destination) => {
    vi.mocked(getCurrentUser).mockResolvedValue(authenticatedUser(role));
    render(
      <RoleGuard role="admin">
        <p>Admin workforce</p>
      </RoleGuard>,
    );

    await waitFor(() => expect(replace).toHaveBeenCalledWith(destination));
    expect(screen.queryByText("Admin workforce")).not.toBeInTheDocument();
  });

  it("renders Admin pages for an authenticated Admin", async () => {
    vi.mocked(getCurrentUser).mockResolvedValue(authenticatedUser("admin"));
    render(
      <RoleGuard role="admin">
        <p>Admin workforce</p>
      </RoleGuard>,
    );

    expect(await screen.findByText("Admin workforce")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("allows any authenticated role through shared account routes", async () => {
    vi.mocked(getCurrentUser).mockResolvedValue(authenticatedUser("reviewer"));
    render(
      <RoleGuard>
        <p>Account profile</p>
      </RoleGuard>,
    );

    expect(await screen.findByText("Account profile")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });
});
