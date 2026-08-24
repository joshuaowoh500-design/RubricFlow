import { afterEach, describe, expect, it, vi } from "vitest";

import { SESSION_LOGOUT_EVENT } from "./annotator-session";
import { ApiError, apiRequest, continueAnnotatorSession, dashboardPathForRole, logout } from "./auth";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("dashboardPathForRole", () => {
  it("routes admins to the admin dashboard", () => {
    expect(dashboardPathForRole("admin")).toBe("/admin");
  });

  it("routes annotators to the annotator dashboard", () => {
    expect(dashboardPathForRole("annotator")).toBe("/annotator");
  });

  it("routes reviewers to the reviewer dashboard", () => {
    expect(dashboardPathForRole("reviewer")).toBe("/reviewer");
  });
});

describe("annotator session API", () => {
  it("continues the session through the explicit activity endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ message: "Session activity recorded" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(continueAnnotatorSession()).resolves.toEqual({
      message: "Session activity recorded",
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/auth/activity",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
      }),
    );
  });

  it("rotates an expired access cookie before retrying meaningful activity", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
        json: async () => ({ detail: "Authentication required" }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ user: { role: "annotator" } }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ message: "Session activity recorded" }),
      });
    vi.stubGlobal("fetch", fetchMock);

    await expect(continueAnnotatorSession()).resolves.toEqual({
      message: "Session activity recorded",
    });
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/auth/refresh",
      expect.objectContaining({ method: "POST" }),
    );
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("announces logout to other annotator tabs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ message: "Logged out" }),
      }),
    );
    const listener = vi.fn();
    window.addEventListener(SESSION_LOGOUT_EVENT, listener);

    await logout("idle");

    expect(listener).toHaveBeenCalledOnce();
    expect((listener.mock.calls[0][0] as CustomEvent).detail).toBe("idle");
    window.removeEventListener(SESSION_LOGOUT_EVENT, listener);
  });
});

describe("API validation errors", () => {
  it("presents structured FastAPI validation details as an actionable field message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        json: async () => ({
          detail: [{ loc: ["body", "source_payload"], msg: "Field required" }],
        }),
      }),
    );

    await expect(apiRequest("/admin/projects/project-id/tasks", { method: "POST" })).rejects.toEqual(
      new ApiError("source_payload: Field required", 422),
    );
  });
});
