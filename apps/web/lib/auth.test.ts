import { describe, expect, it } from "vitest";

import { dashboardPathForRole } from "./auth";

describe("dashboardPathForRole", () => {
  it("routes admins to the admin dashboard", () => {
    expect(dashboardPathForRole("admin")).toBe("/admin");
  });

  it("routes annotators to the annotator dashboard", () => {
    expect(dashboardPathForRole("annotator")).toBe("/annotator");
  });
});
