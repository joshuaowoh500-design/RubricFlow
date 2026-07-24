"use client";

import type { UserRole } from "@rubricflow/types";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  ANNOTATOR_LAST_ACTIVITY_KEY,
  IDLE_AUTOSAVE_EVENT,
  type IdleAutosaveRequest,
  SESSION_LOGOUT_EVENT,
  type SessionLogoutReason,
} from "../lib/annotator-session";
import { ApiError, continueAnnotatorSession, logout } from "../lib/auth";

export const ANNOTATOR_IDLE_WARNING_MS = 8 * 60 * 1000;
export const ANNOTATOR_IDLE_TIMEOUT_MS = 10 * 60 * 1000;

const ACTIVITY_PERSIST_THROTTLE_MS = 15_000;
const POINTER_ACTIVITY_THROTTLE_MS = 1_000;
const AUTOSAVE_GRACE_MS = 2_000;
const CHANNEL_NAME = "rubricflow-annotator-session";

type IdleMessage =
  | { type: "activity"; at: number }
  | { type: "warning"; expiresAt: number }
  | { type: "continued"; at: number }
  | { type: "logout"; reason: SessionLogoutReason };

function countdownLabel(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

async function waitForPendingAutosave(): Promise<void> {
  const pending: Promise<unknown>[] = [];
  const request: IdleAutosaveRequest = {
    waitUntil(promise) {
      pending.push(Promise.resolve(promise));
    },
  };
  window.dispatchEvent(
    new CustomEvent<IdleAutosaveRequest>(IDLE_AUTOSAVE_EVENT, {
      detail: request,
    }),
  );
  if (!pending.length) return;
  await Promise.race([
    Promise.allSettled(pending),
    new Promise((resolve) => window.setTimeout(resolve, AUTOSAVE_GRACE_MS)),
  ]);
}

export function AnnotatorIdleSession() {
  const router = useRouter();
  const pathname = usePathname();
  const [warningDeadline, setWarningDeadline] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [continuing, setContinuing] = useState(false);
  const channelRef = useRef<BroadcastChannel | null>(null);
  const lastActivityRef = useRef(0);
  const warningDeadlineRef = useRef<number | null>(null);
  const lastPersistedRef = useRef(0);
  const lastMouseMoveRef = useRef(0);
  const lastScrollRef = useRef(0);
  const previousPathnameRef = useRef(pathname);
  const stoppedRef = useRef(false);
  const logoutInProgressRef = useRef(false);
  const clockRef = useRef<number | null>(null);
  const staySignedInRef = useRef<HTMLButtonElement>(null);
  const logoutNowRef = useRef<HTMLButtonElement>(null);

  const replaceWarning = useCallback((deadline: number | null) => {
    warningDeadlineRef.current = deadline;
    setWarningDeadline(deadline);
  }, []);

  const stopClock = useCallback(() => {
    if (clockRef.current === null) return;
    window.clearInterval(clockRef.current);
    clockRef.current = null;
  }, []);

  const redirectToLogin = useCallback(
    (reason: SessionLogoutReason) => {
      stoppedRef.current = true;
      stopClock();
      replaceWarning(null);
      window.localStorage.removeItem(ANNOTATOR_LAST_ACTIVITY_KEY);
      router.replace(reason === "idle" ? "/login?reason=idle" : "/login");
      router.refresh();
    },
    [replaceWarning, router, stopClock],
  );

  const broadcast = useCallback((message: IdleMessage) => {
    channelRef.current?.postMessage(message);
  }, []);

  const handleInvalidSession = useCallback(() => {
    broadcast({ type: "logout", reason: "idle" });
    redirectToLogin("idle");
  }, [broadcast, redirectToLogin]);

  const persistActivity = useCallback(
    (at: number, force = false) => {
      if (!force && at - lastPersistedRef.current < ACTIVITY_PERSIST_THROTTLE_MS) return;
      lastPersistedRef.current = at;
      void continueAnnotatorSession().catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 401) {
          handleInvalidSession();
        }
      });
    },
    [handleInvalidSession],
  );

  const recordActivity = useCallback(
    (at: number, options: { announce?: boolean; persist?: boolean } = {}) => {
      if (stoppedRef.current || warningDeadlineRef.current !== null) return;
      lastActivityRef.current = at;
      window.localStorage.setItem(ANNOTATOR_LAST_ACTIVITY_KEY, String(at));
      replaceWarning(null);
      setNow(at);
      if (options.announce !== false) broadcast({ type: "activity", at });
      if (options.persist !== false) persistActivity(at);
    },
    [broadcast, persistActivity, replaceWarning],
  );

  const expireSession = useCallback(async () => {
    if (logoutInProgressRef.current || stoppedRef.current) return;
    logoutInProgressRef.current = true;
    stoppedRef.current = true;
    stopClock();
    replaceWarning(null);
    await waitForPendingAutosave();
    try {
      await logout("idle");
    } catch {
      broadcast({ type: "logout", reason: "idle" });
    } finally {
      redirectToLogin("idle");
    }
  }, [broadcast, redirectToLogin, replaceWarning, stopClock]);

  useEffect(() => {
    stoppedRef.current = false;
    const stored = Number(window.localStorage.getItem(ANNOTATOR_LAST_ACTIVITY_KEY));
    const initialActivity = Number.isFinite(stored) && stored > 0 ? stored : Date.now();
    lastActivityRef.current = initialActivity;
    window.localStorage.setItem(ANNOTATOR_LAST_ACTIVITY_KEY, String(initialActivity));

    if (typeof BroadcastChannel !== "undefined") {
      const channel = new BroadcastChannel(CHANNEL_NAME);
      channelRef.current = channel;
      channel.onmessage = (event: MessageEvent<IdleMessage>) => {
        const message = event.data;
        if (message.type === "activity" || message.type === "continued") {
          stoppedRef.current = false;
          lastActivityRef.current = message.at;
          window.localStorage.setItem(ANNOTATOR_LAST_ACTIVITY_KEY, String(message.at));
          replaceWarning(null);
          setNow(Date.now());
          return;
        }
        if (message.type === "warning") {
          lastActivityRef.current = message.expiresAt - ANNOTATOR_IDLE_TIMEOUT_MS;
          replaceWarning(message.expiresAt);
          setNow(Date.now());
          return;
        }
        redirectToLogin(message.reason);
      };
    }

    return () => {
      channelRef.current?.close();
      channelRef.current = null;
      stoppedRef.current = true;
    };
  }, [redirectToLogin, replaceWarning]);

  useEffect(() => {
    clockRef.current = window.setInterval(() => {
      const current = Date.now();
      setNow(current);
      const sharedActivity = Number(
        window.localStorage.getItem(ANNOTATOR_LAST_ACTIVITY_KEY),
      );
      if (
        Number.isFinite(sharedActivity) &&
        sharedActivity > lastActivityRef.current
      ) {
        lastActivityRef.current = sharedActivity;
        replaceWarning(null);
      }
      const idleFor = current - lastActivityRef.current;
      if (idleFor >= ANNOTATOR_IDLE_TIMEOUT_MS) {
        void expireSession();
        return;
      }
      if (idleFor >= ANNOTATOR_IDLE_WARNING_MS && warningDeadlineRef.current === null) {
        const expiresAt = lastActivityRef.current + ANNOTATOR_IDLE_TIMEOUT_MS;
        replaceWarning(expiresAt);
        broadcast({ type: "warning", expiresAt });
      }
    }, 1_000);
    return stopClock;
  }, [broadcast, expireSession, replaceWarning, stopClock]);

  useEffect(() => {
    function discreteActivity(event: Event) {
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest("[data-session-activity-ignore]")
      ) {
        return;
      }
      recordActivity(Date.now());
    }
    function mouseActivity() {
      const current = Date.now();
      if (current - lastMouseMoveRef.current < POINTER_ACTIVITY_THROTTLE_MS) return;
      lastMouseMoveRef.current = current;
      recordActivity(current);
    }
    function scrollActivity() {
      const current = Date.now();
      if (current - lastScrollRef.current < POINTER_ACTIVITY_THROTTLE_MS) return;
      lastScrollRef.current = current;
      recordActivity(current);
    }

    document.addEventListener("keydown", discreteActivity, true);
    document.addEventListener("click", discreteActivity, true);
    document.addEventListener("touchstart", discreteActivity, true);
    document.addEventListener("input", discreteActivity, true);
    document.addEventListener("change", discreteActivity, true);
    window.addEventListener("mousemove", mouseActivity, true);
    window.addEventListener("scroll", scrollActivity, true);
    return () => {
      document.removeEventListener("keydown", discreteActivity, true);
      document.removeEventListener("click", discreteActivity, true);
      document.removeEventListener("touchstart", discreteActivity, true);
      document.removeEventListener("input", discreteActivity, true);
      document.removeEventListener("change", discreteActivity, true);
      window.removeEventListener("mousemove", mouseActivity, true);
      window.removeEventListener("scroll", scrollActivity, true);
    };
  }, [recordActivity]);

  useEffect(() => {
    if (previousPathnameRef.current === pathname) return;
    previousPathnameRef.current = pathname;
    recordActivity(Date.now());
  }, [pathname, recordActivity]);

  useEffect(() => {
    function synchronizeLogout(event: Event) {
      const reason = (event as CustomEvent<SessionLogoutReason>).detail || "manual";
      broadcast({ type: "logout", reason });
      redirectToLogin(reason);
    }
    window.addEventListener(SESSION_LOGOUT_EVENT, synchronizeLogout);
    return () => window.removeEventListener(SESSION_LOGOUT_EVENT, synchronizeLogout);
  }, [broadcast, redirectToLogin]);

  useEffect(() => {
    if (warningDeadline === null) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    staySignedInRef.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [warningDeadline]);

  async function staySignedIn() {
    if (continuing) return;
    setContinuing(true);
    try {
      await continueAnnotatorSession();
      const at = Date.now();
      stoppedRef.current = false;
      lastPersistedRef.current = at;
      lastActivityRef.current = at;
      window.localStorage.setItem(ANNOTATOR_LAST_ACTIVITY_KEY, String(at));
      replaceWarning(null);
      setNow(at);
      broadcast({ type: "continued", at });
    } catch {
      handleInvalidSession();
    } finally {
      setContinuing(false);
    }
  }

  async function logOutNow() {
    if (logoutInProgressRef.current) return;
    logoutInProgressRef.current = true;
    try {
      await logout("manual");
    } finally {
      redirectToLogin("manual");
    }
  }

  function trapFocus(event: React.KeyboardEvent<HTMLElement>) {
    if (event.key !== "Tab") return;
    const first = staySignedInRef.current;
    const last = logoutNowRef.current;
    if (!first || !last) return;
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  if (warningDeadline === null) return null;

  const remainingSeconds = Math.max(0, Math.ceil((warningDeadline - now) / 1_000));
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/80 p-4">
      <section
        aria-describedby="idle-session-description"
        aria-labelledby="idle-session-title"
        aria-modal="true"
        className="w-full max-w-md rounded-2xl border border-amber-700 bg-slate-950 p-6 shadow-2xl"
        onKeyDown={trapFocus}
        role="dialog"
      >
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-amber-400">
          Session warning
        </p>
        <h2 className="mt-3 text-2xl font-semibold" id="idle-session-title">
          Your session will expire in 2 minutes
        </h2>
        <p className="mt-3 text-sm text-slate-300" id="idle-session-description">
          For your security, RubricFlow signs inactive annotators out after 10 minutes. Your current
          evaluation will remain on this page if you stay signed in.
        </p>
        <p aria-live="polite" className="mt-5 text-4xl font-semibold tabular-nums text-amber-300">
          {countdownLabel(remainingSeconds)}
        </p>
        <div className="mt-6 flex flex-col gap-3 sm:flex-row">
          <button
            className="rounded-lg bg-sky-500 px-4 py-2.5 font-semibold text-slate-950 disabled:opacity-50"
            disabled={continuing}
            onClick={() => void staySignedIn()}
            ref={staySignedInRef}
            type="button"
          >
            {continuing ? "Checking session…" : "Stay signed in"}
          </button>
          <button
            className="rounded-lg border border-slate-600 px-4 py-2.5 font-semibold text-slate-100"
            onClick={() => void logOutNow()}
            ref={logoutNowRef}
            type="button"
          >
            Log out now
          </button>
        </div>
      </section>
    </div>
  );
}

export function AuthenticatedIdleSession({ role }: { role: UserRole }) {
  return role === "annotator" ? <AnnotatorIdleSession /> : null;
}
