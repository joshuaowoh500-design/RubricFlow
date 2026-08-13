import { render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import { DashboardShell } from "./dashboard-shell";

let pathname = "/admin";

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
}));

vi.mock("../lib/auth", async () => {
  const actual = await vi.importActual<typeof import("../lib/auth")>("../lib/auth");
  return { ...actual, apiRequest: vi.fn() };
});

describe("Application navigation shell", () => {
  beforeEach(() => {
    pathname = "/admin";
    vi.mocked(apiRequest).mockReset();
  });

  it("shows only Admin destinations and marks the active location", () => {
    render(<DashboardShell title="Admin dashboard"><p>Content</p></DashboardShell>);

    const primary = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(primary).toHaveTextContent("Organizations");
    expect(primary).toHaveTextContent("Workforce");
    expect(primary).not.toHaveTextContent("Task queue");
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveAttribute("href", "#main-content");
  });

  it.each([
    ["/annotator/assignments/assignment-1", "Task queue", "Organizations"],
    ["/reviewer/reviews/review-1", "Review queue", "Workforce"],
  ])("keeps %s focused on its role-specific queue", (route, expected, hidden) => {
    pathname = route;
    render(<DashboardShell title="Current work"><p>Work</p></DashboardShell>);

    const primary = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(primary).toHaveTextContent(expected);
    expect(primary).not.toHaveTextContent(hidden);
    expect(within(primary).getByRole("link", { name: expected })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Account" })).toHaveAttribute("href", "/account");
  });

  it("resolves authorized organization names for context and breadcrumbs", async () => {
    pathname = "/admin/organizations/org-1/projects";
    vi.mocked(apiRequest).mockResolvedValue({
      items: [{ id: "org-1", name: "Acme Quality", slug: "acme", is_active: true, created_at: "2026-08-13", updated_at: "2026-08-13", created_by_id: "admin-1" }],
      page: 1,
      page_size: 100,
      total: 1,
      pages: 1,
    });

    render(<DashboardShell title="Projects"><p>Projects</p></DashboardShell>);

    await waitFor(() => expect(screen.getAllByText("Acme Quality").length).toBeGreaterThan(1));
    expect(apiRequest).toHaveBeenCalledWith("/admin/organizations?page=1&page_size=100");
    expect(screen.getByRole("navigation", { name: "Breadcrumb" })).toHaveTextContent("Acme Quality");
  });

  it("renders project navigation context with human labels", () => {
    pathname = "/admin/projects/project-1";
    render(
      <DashboardShell
        breadcrumbs={[{ label: "Organizations", href: "/admin/organizations" }, { label: "Organization" }, { label: "Project" }]}
        context={{ organization: { id: "org-1", name: "Acme Quality" }, project: { id: "project-1", name: "Safety Evaluation" } }}
        title="Safety Evaluation"
      >
        <p>Overview</p>
      </DashboardShell>,
    );

    expect(screen.getAllByText("Acme Quality").length).toBeGreaterThan(1);
    expect(screen.getAllByText("Safety Evaluation").length).toBeGreaterThan(1);
    expect(screen.queryByText("org-1")).not.toBeInTheDocument();
    expect(screen.queryByText("project-1")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Workforce" })).toHaveAttribute("href", "/admin/workforce?organization_id=org-1&project_id=project-1");
    expect(screen.getByRole("link", { name: "Acme Quality" })).toHaveAttribute("href", "/admin/organizations/org-1/projects");
  });
});
