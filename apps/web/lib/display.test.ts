import { describe, expect, it } from "vitest";

import { displayLabel, formatDateTime, roleLabel, taskLabel, userIdentity } from "./display";

describe("human-readable display standards", () => {
  it("normalizes roles and lifecycle values without changing their meaning", () => {
    expect(roleLabel("admin")).toBe("Organization Admin");
    expect(roleLabel("owner")).toBe("Owner");
    expect(displayLabel("awaiting_review")).toBe("Awaiting review");
    expect(displayLabel("in_progress")).toBe("In progress");
  });

  it("uses names first and disambiguates duplicate-name contexts with email", () => {
    const user = { display_name: "Jane Doe", username: "jane.doe", email: "jane@example.com" };
    expect(userIdentity(user)).toBe("Jane Doe");
    expect(userIdentity(user, { includeUsername: true })).toBe("Jane Doe · @jane.doe");
    expect(userIdentity(user, { includeEmail: true })).toBe("Jane Doe — jane@example.com");
    expect(userIdentity({ display_name: "", email: "fallback@example.com" })).toBe("fallback@example.com");
  });

  it("builds stable task labels without exposing task UUIDs", () => {
    expect(taskLabel("TASK-1042", "text")).toBe("TASK-1042 — Text");
    expect(taskLabel("", "video")).toBe("Task without external ID — Video");
  });

  it("formats readable timestamps and safe fallbacks", () => {
    expect(formatDateTime("2026-08-13T12:30:00Z")).not.toContain("T12:30:00");
    expect(formatDateTime(null)).toBe("Not recorded");
  });
});
