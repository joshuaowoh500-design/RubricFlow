import { describe, expect, it } from "vitest";

import { allowedValue, positiveInt, replaceListQuery, uuidValue } from "./list-state";

describe("URL-backed list state", () => {
  it("normalizes invalid pages and enum filters safely", () => {
    expect(positiveInt("-2", 1)).toBe(1);
    expect(positiveInt("not-a-number", 3)).toBe(3);
    expect(positiveInt("999", 1, 100)).toBe(100);
    expect(allowedValue("unknown", ["active", "paused"] as const, "active")).toBe("active");
    expect(uuidValue("not-a-uuid")).toBe("");
    expect(uuidValue("7db5357c-f01e-457d-a084-28e06c6b37c3")).toBe("7db5357c-f01e-457d-a084-28e06c6b37c3");
  });

  it("preserves unrelated context while replacing meaningful list state", () => {
    const current = new URLSearchParams("section=tasks&taskPage=4&priority=1");
    expect(replaceListQuery("/admin/projects/project-1", current, {
      taskPage: 2,
      taskSearch: "quality 101",
      taskStatus: "pending",
    })).toBe("/admin/projects/project-1?section=tasks&taskPage=2&priority=1&taskSearch=quality+101&taskStatus=pending");
  });

  it("removes only page defaults and keeps legitimate numeric filters", () => {
    const result = replaceListQuery("/admin", new URLSearchParams(), {
      taskPage: 1,
      pageSize: 25,
      priority: 1,
    });
    expect(result).toBe("/admin?priority=1");
  });
});
