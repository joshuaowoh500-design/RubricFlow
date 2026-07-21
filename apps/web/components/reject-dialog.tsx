"use client";

import type { RejectionReasonSnapshot } from "@rubricflow/types";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";

export function RejectDialog({
  busy,
  onClose,
  onConfirm,
  reasons,
}: {
  busy: boolean;
  onClose: () => void;
  onConfirm: (reason: string, comment: string | null) => Promise<void>;
  reasons: RejectionReasonSnapshot[];
}) {
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const dialogRef = useRef<HTMLFormElement | null>(null);
  const configuredReason = useMemo(
    () => reasons.find((item) => item.value === reason),
    [reason, reasons],
  );

  useEffect(() => {
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape" && !busy) onClose();
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [busy, onClose]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!configuredReason) {
      setError("Choose a rejection reason.");
      return;
    }
    if (configuredReason.comment_required && !comment.trim()) {
      setError("Add a comment for this rejection reason.");
      return;
    }
    setError("");
    await onConfirm(configuredReason.value, comment.trim() || null);
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <form
        aria-labelledby="reject-title"
        aria-modal="true"
        className="w-full max-w-lg rounded-xl border border-slate-700 bg-slate-950 p-6 shadow-2xl"
        onKeyDown={(event) => {
          if (event.key !== "Tab" || !dialogRef.current) return;
          const controls = Array.from(
            dialogRef.current.querySelectorAll<HTMLElement>(
              "button:not([disabled]), input:not([disabled]), textarea:not([disabled])",
            ),
          );
          const first = controls[0];
          const last = controls.at(-1);
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
        }}
        onSubmit={submit}
        ref={dialogRef}
        role="dialog"
      >
        <h2 className="text-xl font-semibold" id="reject-title">
          Reject this task?
        </h2>
        <p className="mt-2 text-sm leading-6 text-slate-300">
          Rejection completes the assignment and permanently locks this evaluation. Confirm only when the task cannot be evaluated.
        </p>
        <fieldset className="mt-5 space-y-2">
          <legend className="mb-2 font-medium">Reason</legend>
          {reasons.map((item, index) => (
            <label className="flex gap-3 rounded-lg border border-slate-800 p-3" key={item.value}>
              <input
                autoFocus={index === 0}
                checked={reason === item.value}
                name="rejection-reason"
                onChange={() => setReason(item.value)}
                type="radio"
              />
              <span>
                {item.label}
                {item.comment_required ? <span className="ml-2 text-xs text-rose-300">Comment required</span> : null}
              </span>
            </label>
          ))}
        </fieldset>
        <label className="mt-5 block text-sm">
          Additional comment
          <textarea
            className="mt-2 min-h-28 w-full rounded-lg border border-slate-700 bg-slate-900 p-3"
            maxLength={10000}
            onChange={(event) => setComment(event.target.value)}
            value={comment}
          />
        </label>
        {error ? <p className="mt-3 text-sm text-rose-300" role="alert">{error}</p> : null}
        <div className="mt-6 flex justify-end gap-3">
          <button className="rounded-lg border border-slate-700 px-4 py-2" disabled={busy} onClick={onClose} type="button">
            Cancel
          </button>
          <button className="rounded-lg bg-rose-500 px-4 py-2 font-semibold text-white disabled:opacity-60" disabled={busy} type="submit">
            {busy ? "Rejecting…" : "Confirm rejection"}
          </button>
        </div>
      </form>
    </div>
  );
}
