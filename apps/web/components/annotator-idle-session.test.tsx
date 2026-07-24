import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ANNOTATOR_LAST_ACTIVITY_KEY,
  IDLE_AUTOSAVE_EVENT,
  type IdleAutosaveRequest,
} from "../lib/annotator-session";
import { apiRequest } from "../lib/auth";
import {
  ANNOTATOR_IDLE_TIMEOUT_MS,
  ANNOTATOR_IDLE_WARNING_MS,
  AnnotatorIdleSession,
  AuthenticatedIdleSession,
} from "./annotator-idle-session";

const replace = vi.fn();
const refresh = vi.fn();
let pathname = "/annotator";

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace, refresh }),
}));

type ChannelMessage = {
  type: "activity" | "continued" | "warning" | "logout";
  at?: number;
  expiresAt?: number;
  reason?: "idle" | "manual";
};

class MockBroadcastChannel {
  static instances: MockBroadcastChannel[] = [];

  onmessage: ((event: MessageEvent<ChannelMessage>) => void) | null = null;
  messages: ChannelMessage[] = [];

  constructor(public readonly name: string) {
    MockBroadcastChannel.instances.push(this);
  }

  postMessage(message: ChannelMessage) {
    this.messages.push(message);
    for (const channel of MockBroadcastChannel.instances) {
      if (channel !== this && channel.name === this.name) {
        channel.onmessage?.({ data: message } as MessageEvent<ChannelMessage>);
      }
    }
  }

  close() {
    MockBroadcastChannel.instances = MockBroadcastChannel.instances.filter(
      (channel) => channel !== this,
    );
  }
}

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function advance(milliseconds: number) {
  act(() => {
    vi.advanceTimersByTime(milliseconds);
  });
}

async function advanceAsync(milliseconds: number) {
  await act(async () => {
    vi.advanceTimersByTime(milliseconds);
    await Promise.resolve();
    await Promise.resolve();
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-07-24T00:00:00Z"));
  pathname = "/annotator";
  replace.mockReset();
  refresh.mockReset();
  localStorage.clear();
  MockBroadcastChannel.instances = [];
  vi.stubGlobal("BroadcastChannel", MockBroadcastChannel);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: string | URL | Request) => {
      const url = String(input);
      if (url.endsWith("/auth/activity")) {
        return response({ message: "Session activity recorded" });
      }
      if (url.endsWith("/auth/logout")) {
        return response({ message: "Logged out" });
      }
      return response({ ok: true });
    }),
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("AnnotatorIdleSession", () => {
  it("does not warn before eight minutes and warns at eight minutes", () => {
    render(<AnnotatorIdleSession />);

    advance(ANNOTATOR_IDLE_WARNING_MS - 1_000);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    advance(1_000);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("2:00")).toBeInTheDocument();
  });

  it("shows a live countdown", () => {
    render(<AnnotatorIdleSession />);
    advance(ANNOTATOR_IDLE_WARNING_MS);

    expect(screen.getByText("2:00")).toBeInTheDocument();
    advance(1_000);
    expect(screen.getByText("1:59")).toBeInTheDocument();
  });

  it("resets the timer after meaningful activity", () => {
    render(<AnnotatorIdleSession />);
    advance(7 * 60 * 1_000);

    fireEvent.keyDown(document.body, { key: "a" });
    advance(ANNOTATOR_IDLE_WARNING_MS - 1_000);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    advance(1_000);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("treats route navigation as meaningful activity", () => {
    const view = render(<AnnotatorIdleSession />);
    advance(7 * 60 * 1_000);

    pathname = "/annotator/assignments/assignment-1";
    view.rerender(<AnnotatorIdleSession />);
    advance(ANNOTATOR_IDLE_WARNING_MS - 1_000);

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("continues a valid session and closes the warning", async () => {
    render(<AnnotatorIdleSession />);
    advance(ANNOTATOR_IDLE_WARNING_MS);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/auth/activity",
      expect.objectContaining({ method: "POST" }),
    );
    advance(ANNOTATOR_IDLE_WARNING_MS - 1_000);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("redirects to login when session continuation fails", async () => {
    vi.mocked(fetch).mockImplementation(async (input: string | URL | Request) => {
      if (String(input).endsWith("/auth/activity")) {
        return response({ detail: "Session expired due to inactivity" }, 401);
      }
      return response({ message: "Logged out" });
    });
    render(<AnnotatorIdleSession />);
    advance(ANNOTATOR_IDLE_WARNING_MS);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Stay signed in" }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(replace).toHaveBeenCalledWith("/login?reason=idle");
  });

  it("logs out automatically at ten minutes", async () => {
    render(<AnnotatorIdleSession />);

    await advanceAsync(ANNOTATOR_IDLE_TIMEOUT_MS);

    expect(replace).toHaveBeenCalledWith("/login?reason=idle");
    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/auth/logout",
      expect.objectContaining({ method: "POST" }),
    );
    expect(localStorage.getItem(ANNOTATOR_LAST_ACTIVITY_KEY)).toBeNull();
  });

  it("gives a pending evaluation autosave a bounded chance to finish", async () => {
    let finishAutosave: (() => void) | undefined;
    const pendingAutosave = new Promise<void>((resolve) => {
      finishAutosave = resolve;
    });
    const registerAutosave = (event: Event) => {
      (event as CustomEvent<IdleAutosaveRequest>).detail.waitUntil(pendingAutosave);
    };
    window.addEventListener(IDLE_AUTOSAVE_EVENT, registerAutosave);
    render(<AnnotatorIdleSession />);

    await advanceAsync(ANNOTATOR_IDLE_TIMEOUT_MS);
    expect(fetch).not.toHaveBeenCalledWith(
      "http://localhost:8000/auth/logout",
      expect.anything(),
    );

    await act(async () => {
      finishAutosave?.();
      await pendingAutosave;
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/auth/logout",
      expect.objectContaining({ method: "POST" }),
    );
    window.removeEventListener(IDLE_AUTOSAVE_EVENT, registerAutosave);
  });

  it("supports immediate logout from the warning", async () => {
    render(<AnnotatorIdleSession />);
    advance(ANNOTATOR_IDLE_WARNING_MS);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Log out now" }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(replace).toHaveBeenCalledWith("/login");
    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/auth/logout",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("does not treat background API requests or autosave as activity", async () => {
    render(<AnnotatorIdleSession />);
    advance(7 * 60 * 1_000);

    await apiRequest<{ ok: boolean }>("/annotator/evaluations/example/responses", {
      method: "PUT",
      body: JSON.stringify({ version: 1, responses: [] }),
    });
    advance(60 * 1_000);

    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it.each([
    ["admin", "admin"],
    ["organization owner", "admin"],
    ["reviewer", "reviewer"],
  ] as const)("does not mount the idle timeout for an authenticated %s", (_label, role) => {
    render(<AuthenticatedIdleSession role={role} />);

    advance(ANNOTATOR_IDLE_TIMEOUT_MS);

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("synchronizes activity received from another annotator tab", () => {
    render(<AnnotatorIdleSession />);
    const channel = MockBroadcastChannel.instances[0];
    advance(7 * 60 * 1_000);
    const crossTabActivity = Date.now();

    channel.onmessage?.({
      data: { type: "activity", at: crossTabActivity },
    } as MessageEvent<ChannelMessage>);
    advance(ANNOTATOR_IDLE_WARNING_MS - 1_000);

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    advance(1_000);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("synchronizes warning and continuation state across tabs", () => {
    render(<AnnotatorIdleSession />);
    const channel = MockBroadcastChannel.instances[0];
    const expiresAt = Date.now() + 2 * 60 * 1_000;

    act(() => {
      channel.onmessage?.({
        data: { type: "warning", expiresAt },
      } as MessageEvent<ChannelMessage>);
    });
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    act(() => {
      channel.onmessage?.({
        data: { type: "continued", at: Date.now() },
      } as MessageEvent<ChannelMessage>);
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("synchronizes logout received from another annotator tab", () => {
    render(<AnnotatorIdleSession />);
    const channel = MockBroadcastChannel.instances[0];

    act(() => {
      channel.onmessage?.({
        data: { type: "logout", reason: "idle" },
      } as MessageEvent<ChannelMessage>);
    });

    expect(replace).toHaveBeenCalledWith("/login?reason=idle");
    expect(localStorage.getItem(ANNOTATOR_LAST_ACTIVITY_KEY)).toBeNull();
  });
});
