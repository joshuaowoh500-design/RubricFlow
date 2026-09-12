import { describe, expect, it } from "vitest";

import { projectSectionFromQuery, projectSectionHref } from "./navigation";

describe("Project navigation state", () => {
  it("supports direct section links and falls back safely", () => {
    expect(projectSectionFromQuery("evaluations")).toBe("evaluations");
    expect(projectSectionFromQuery("exports")).toBe("exports");
    expect(projectSectionFromQuery("not-a-section")).toBe("overview");
    expect(projectSectionFromQuery(null)).toBe("overview");
  });

  it("writes section state to the URL while preserving unrelated query state", () => {
    expect(projectSectionHref("/admin/projects/project-1", "page=2", "tasks")).toBe(
      "/admin/projects/project-1?page=2&section=tasks",
    );
    expect(projectSectionHref("/admin/projects/project-1", "section=tasks&focus=settings", "overview")).toBe(
      "/admin/projects/project-1",
    );
    expect(projectSectionHref("/admin/projects/project-1", "", "overview", "settings")).toBe(
      "/admin/projects/project-1?focus=settings",
    );
  });
});
