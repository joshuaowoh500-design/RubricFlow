import type { UserRole } from "@rubricflow/types";

export const ANNOTATOR_LAST_ACTIVITY_KEY = "rubricflow:annotator:last-activity";
export const SESSION_LOGOUT_EVENT = "rubricflow:session-logout";
export const IDLE_AUTOSAVE_EVENT = "rubricflow:idle-autosave";

export type SessionLogoutReason = "idle" | "manual";

export type IdleAutosaveRequest = {
  waitUntil(promise: Promise<unknown>): void;
};

export function initializeIdleSession(role: UserRole): void {
  if (typeof window === "undefined") return;
  if (role === "annotator") {
    window.localStorage.setItem(ANNOTATOR_LAST_ACTIVITY_KEY, String(Date.now()));
    return;
  }
  window.localStorage.removeItem(ANNOTATOR_LAST_ACTIVITY_KEY);
}

export function notifySessionLogout(reason: SessionLogoutReason): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<SessionLogoutReason>(SESSION_LOGOUT_EVENT, {
      detail: reason,
    }),
  );
}
