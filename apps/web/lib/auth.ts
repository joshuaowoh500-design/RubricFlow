import type { AuthenticatedUser, AuthResponse, UserRole } from "@rubricflow/types";

import {
  notifySessionLogout,
  type SessionLogoutReason,
} from "./annotator-session";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
  }
}

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as {
      detail?:
        | string
        | { message?: string; errors?: Record<string, string> }
        | Array<{ loc?: Array<string | number>; msg?: string }>;
    };
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      const messages = body.detail.flatMap((issue) => {
        if (!issue.msg) return [];
        const field = issue.loc?.filter((part) => part !== "body").at(-1);
        return [field ? `${String(field)}: ${issue.msg}` : issue.msg];
      });
      if (messages.length) return messages.join("; ");
    }
    if (!Array.isArray(body.detail) && body.detail?.message) return body.detail.message;
    return "Request failed";
  } catch {
    return "Request failed";
  }
}

async function request<T>(path: string, init?: RequestInit, retry = true): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  if (response.status === 401 && retry && path !== "/auth/login" && path !== "/auth/refresh") {
    const refreshed = await fetch(`${API_URL}/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });
    if (refreshed.ok) {
      return request<T>(path, init, false);
    }
  }
  if (!response.ok) {
    throw new ApiError(await parseError(response), response.status);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  return request<T>(path, init);
}

export function login(email: string, password: string): Promise<AuthResponse> {
  return request<AuthResponse>(
    "/auth/login",
    { method: "POST", body: JSON.stringify({ email, password }) },
    false,
  );
}

export function getCurrentUser(): Promise<AuthenticatedUser> {
  return request<AuthenticatedUser>("/auth/me");
}

export function continueAnnotatorSession(): Promise<{ message: string }> {
  return request<{ message: string }>("/auth/activity", { method: "POST" });
}

export async function logout(reason: SessionLogoutReason = "manual"): Promise<void> {
  try {
    await request<{ message: string }>("/auth/logout", { method: "POST" }, false);
  } finally {
    notifySessionLogout(reason);
  }
}

export function dashboardPathForRole(role: UserRole): "/admin" | "/annotator" | "/reviewer" {
  if (role === "admin") return "/admin";
  return role === "reviewer" ? "/reviewer" : "/annotator";
}
