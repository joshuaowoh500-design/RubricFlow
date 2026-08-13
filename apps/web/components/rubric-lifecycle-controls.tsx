"use client";

import type { Rubric } from "@rubricflow/types";
import { useState } from "react";

import { displayLabel } from "../lib/display";

type Props = {
  rubric: Rubric;
  onPublish: () => Promise<void>;
  onArchive: () => Promise<void>;
  onCreateVersion: () => Promise<void>;
};

export function RubricLifecycleControls({
  rubric,
  onPublish,
  onArchive,
  onCreateVersion,
}: Props) {
  const [pendingAction, setPendingAction] = useState<"publish" | "archive" | "version" | null>(
    null,
  );
  const [error, setError] = useState("");

  async function run(
    actionName: "publish" | "archive" | "version",
    action: () => Promise<void>,
  ) {
    setPendingAction(actionName);
    setError("");
    try {
      await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update rubric.");
    } finally {
      setPendingAction(null);
    }
  }

  const editable = rubric.status === "draft";
  const busy = pendingAction !== null;
  return (
    <div className="rounded-xl border border-slate-800 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-semibold">
          {rubric.name} · v{rubric.version}
        </h3>
        <span className="rounded-full bg-slate-800 px-2.5 py-1 text-xs uppercase text-slate-200">
          {displayLabel(rubric.status)}
        </span>
        <span className="text-xs text-slate-400">
          Editing allowed: {editable ? "Yes" : "No"}
        </span>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {rubric.status === "draft" ? (
          <button
            aria-busy={pendingAction === "publish"}
            className="rounded-lg bg-emerald-400 px-3 py-2 text-sm font-semibold text-slate-950 disabled:opacity-50"
            disabled={busy}
            onClick={() => run("publish", onPublish)}
            type="button"
          >
            {pendingAction === "publish" ? "Publishing…" : "Publish draft"}
          </button>
        ) : null}
        {rubric.status === "published" ? (
          <button
            aria-busy={pendingAction === "archive"}
            className="rounded-lg bg-amber-300 px-3 py-2 text-sm font-semibold text-slate-950 disabled:opacity-50"
            disabled={busy}
            onClick={() => run("archive", onArchive)}
            type="button"
          >
            {pendingAction === "archive" ? "Archiving…" : "Archive rubric"}
          </button>
        ) : null}
        <button
          aria-busy={pendingAction === "version"}
          className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 disabled:opacity-50"
          disabled={busy}
          onClick={() => run("version", onCreateVersion)}
          type="button"
        >
          {pendingAction === "version" ? "Creating version…" : "Create new version"}
        </button>
      </div>
      {error ? <p className="mt-3 text-sm text-rose-300" role="alert">{error}</p> : null}
    </div>
  );
}
