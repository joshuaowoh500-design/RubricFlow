"use client";

import type {
  AdminEvaluationDetail,
  CriterionSnapshot,
  Evaluation,
  EvaluationNavigation,
  ResponseValue,
} from "@rubricflow/types";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  IDLE_AUTOSAVE_EVENT,
  type IdleAutosaveRequest,
} from "../lib/annotator-session";
import { ApiError, apiRequest } from "../lib/auth";
import { displayLabel, formatDateTime, userIdentity } from "../lib/display";
import { DynamicRubricForm, emptyResponse, type EvaluationValues } from "./dynamic-rubric-form";
import { InstructionPanel } from "./instruction-panel";
import { MediaViewer } from "./media-viewer";
import { RejectDialog } from "./reject-dialog";
import { TaskNavigation } from "./task-navigation";

type SaveStatus = "idle" | "saving" | "saved" | "failed" | "conflict";

function valuesFromEvaluation(evaluation: Evaluation): EvaluationValues {
  return Object.fromEntries(
    evaluation.responses.map((response) => [
      response.criterion_id,
      {
        numeric_value: response.numeric_value,
        boolean_value: response.boolean_value,
        text_value: response.text_value,
        selected_options: response.selected_options,
      },
    ]),
  );
}

function validateCriterion(criterion: CriterionSnapshot, value: ResponseValue): string | null {
  const required = criterion.is_required || criterion.configuration.is_final_rationale;
  if (criterion.criterion_type === "numeric_score") {
    if (value.numeric_value === null) return required ? "Choose a score." : null;
    if (
      (criterion.minimum_score !== null && value.numeric_value < criterion.minimum_score) ||
      (criterion.maximum_score !== null && value.numeric_value > criterion.maximum_score)
    ) {
      return `Choose a score from ${criterion.minimum_score} to ${criterion.maximum_score}.`;
    }
  }
  if (criterion.criterion_type === "boolean" && value.boolean_value === null && required) {
    return "Choose Yes or No.";
  }
  if (criterion.criterion_type === "text" && required && !value.text_value?.trim()) {
    return criterion.configuration.is_final_rationale ? "Add a final rationale." : "Enter a response.";
  }
  if (criterion.criterion_type === "single_select" || criterion.criterion_type === "multi_select") {
    const selected = value.selected_options || [];
    if (required && selected.length === 0) return "Choose at least one option.";
    if (criterion.criterion_type === "single_select" && selected.length > 1) return "Choose one option.";
    if (selected.some((option) => !criterion.allowed_options?.includes(option))) return "Choose only listed options.";
    if (
      selected.some((option) => criterion.configuration.exclusive_options.includes(option)) &&
      selected.length > 1
    ) {
      return "The no-issue option cannot be combined with other issues.";
    }
    if (
      selected.some((option) => criterion.configuration.comment_required_options.includes(option)) &&
      !value.text_value?.trim()
    ) {
      return "Add a supporting comment for the selected option.";
    }
  }
  return null;
}

function validateEvaluation(evaluation: Evaluation, values: EvaluationValues): Record<string, string> {
  const errors: Record<string, string> = {};
  evaluation.rubric.criteria.forEach((criterion) => {
    if (criterion.criterion_type === "rejection_reason" && criterion.configuration.render_as !== "normal") return;
    const error = validateCriterion(criterion, values[criterion.id] || emptyResponse());
    if (error) errors[criterion.id] = error;
  });
  return errors;
}

function ReviewFeedback({ evaluation }: { evaluation: Evaluation }) {
  if (!evaluation.review_feedback?.length) return null;
  const criteria = new Map(evaluation.rubric.criteria.map((criterion) => [criterion.id, criterion.name]));
  return (
    <section className="rounded-xl border border-amber-800 bg-amber-950/30 p-4" aria-label="Reviewer feedback">
      <h3 className="font-semibold text-amber-100">Returned by reviewer</h3>
      <p className="mt-1 text-sm text-amber-200/80">Address this feedback, then submit the evaluation again.</p>
      <ul className="mt-3 space-y-2 text-sm text-slate-200">
        {evaluation.review_feedback.map((feedback) => <li className="rounded-lg bg-slate-950/50 p-3" key={feedback.id}><span className="text-xs font-semibold uppercase text-amber-300">{feedback.criterion_id ? criteria.get(feedback.criterion_id) || "Criterion" : "Overall"}</span><p className="mt-1">{feedback.comment}</p></li>)}
      </ul>
    </section>
  );
}

export function EvaluationWorkspace({
  initialEvaluation,
  navigation,
}: {
  initialEvaluation: Evaluation;
  navigation: EvaluationNavigation | null;
}) {
  const [evaluation, setEvaluation] = useState(initialEvaluation);
  const [values, setValues] = useState<EvaluationValues>(() => valuesFromEvaluation(initialEvaluation));
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saveStatus, setSaveStatus] = useState<SaveStatus>("idle");
  const [message, setMessage] = useState("");
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const evaluationRef = useRef(evaluation);
  const valuesRef = useRef(values);
  const dirtyRef = useRef(dirty);
  const savingRef = useRef<Promise<Evaluation> | null>(null);

  useEffect(() => {
    evaluationRef.current = evaluation;
  }, [evaluation]);
  useEffect(() => {
    valuesRef.current = values;
  }, [values]);
  useEffect(() => {
    dirtyRef.current = dirty;
  }, [dirty]);

  const saveDirty = useCallback(async (): Promise<Evaluation> => {
    if (savingRef.current) return savingRef.current;
    const changedIds = [...dirtyRef.current];
    if (!changedIds.length) return evaluationRef.current;
    const sentValues = Object.fromEntries(changedIds.map((id) => [id, valuesRef.current[id] || emptyResponse()]));
    const current = evaluationRef.current;
    setSaveStatus("saving");
    setMessage("");

    async function attempt(retry: boolean): Promise<Evaluation> {
      try {
        return await apiRequest<Evaluation>(`/annotator/evaluations/${current.id}/responses`, {
          method: "PUT",
          body: JSON.stringify({
            version: current.version,
            responses: changedIds.map((criterionId) => ({
              criterion_id: criterionId,
              ...sentValues[criterionId],
            })),
          }),
        });
      } catch (cause) {
        if (
          retry &&
          ((cause instanceof ApiError && cause.status >= 500) || cause instanceof TypeError)
        ) {
          await new Promise((resolve) => window.setTimeout(resolve, 600));
          return attempt(false);
        }
        throw cause;
      }
    }

    const pending = attempt(true);
    savingRef.current = pending;
    try {
      const saved = await pending;
      const serverValues = valuesFromEvaluation(saved);
      setEvaluation(saved);
      setValues((currentValues) => {
        const next = { ...currentValues };
        changedIds.forEach((id) => {
          if (JSON.stringify(currentValues[id]) === JSON.stringify(sentValues[id])) {
            next[id] = serverValues[id] || emptyResponse();
          }
        });
        return next;
      });
      const remainingDirty = new Set(dirtyRef.current);
      changedIds.forEach((id) => {
        if (JSON.stringify(valuesRef.current[id]) === JSON.stringify(sentValues[id])) {
          remainingDirty.delete(id);
        }
      });
      setDirty(remainingDirty);
      setSaveStatus(remainingDirty.size ? "idle" : "saved");
      return saved;
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) {
        setSaveStatus("conflict");
        setMessage("Newer work exists on the server. Your unsaved answers are preserved; refresh before saving again.");
      } else {
        setSaveStatus("failed");
        setMessage(cause instanceof Error ? cause.message : "Save failed. Your answers remain on this page.");
      }
      throw cause;
    } finally {
      savingRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!dirty.size || saveStatus !== "idle") return;
    const timer = window.setTimeout(() => {
      void saveDirty().catch(() => undefined);
    }, 700);
    return () => window.clearTimeout(timer);
  }, [dirty, saveDirty, saveStatus]);

  useEffect(() => {
    function warnBeforeLeaving(event: BeforeUnloadEvent) {
      if (!dirtyRef.current.size) return;
      event.preventDefault();
    }
    window.addEventListener("beforeunload", warnBeforeLeaving);
    return () => window.removeEventListener("beforeunload", warnBeforeLeaving);
  }, []);

  useEffect(() => {
    function prepareIdleLogout(event: Event) {
      const request = (event as CustomEvent<IdleAutosaveRequest>).detail;
      request.waitUntil(saveDirty());
    }
    window.addEventListener(IDLE_AUTOSAVE_EVENT, prepareIdleLogout);
    return () => window.removeEventListener(IDLE_AUTOSAVE_EVENT, prepareIdleLogout);
  }, [saveDirty]);

  const submitEvaluation = useCallback(async () => {
    const validationErrors = validateEvaluation(evaluationRef.current, valuesRef.current);
    setErrors(validationErrors);
    if (Object.keys(validationErrors).length) {
      setMessage("Complete the highlighted required fields before submitting.");
      document
        .getElementById(`criterion-${Object.keys(validationErrors)[0]}`)
        ?.scrollIntoView?.({ behavior: "smooth" });
      return;
    }
    setSubmitting(true);
    setMessage("");
    try {
      const saved = await saveDirty();
      const submitted = await apiRequest<Evaluation>(`/annotator/evaluations/${saved.id}/submit`, {
        method: "POST",
        body: JSON.stringify({ version: saved.version }),
      });
      setEvaluation(submitted);
      setValues(valuesFromEvaluation(submitted));
      setDirty(new Set());
      setSaveStatus("saved");
      setMessage("Evaluation submitted and locked.");
    } catch (cause) {
      if (!(cause instanceof ApiError && cause.status === 409)) {
        setMessage(cause instanceof Error ? cause.message : "Submission failed. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }, [saveDirty]);

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      const typing = target?.tagName === "INPUT" || target?.tagName === "TEXTAREA" || target?.tagName === "SELECT";
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void saveDirty().catch(() => undefined);
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        void submitEvaluation();
      }
      if (
        !typing &&
        !event.metaKey &&
        !event.ctrlKey &&
        event.key.toLowerCase() === "r" &&
        !["submitted", "rejected"].includes(evaluationRef.current.status) &&
        evaluationRef.current.rubric.instructions.rejection_reasons.length
      ) {
        event.preventDefault();
        setRejectOpen(true);
      }
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, [saveDirty, submitEvaluation]);

  function updateValue(criterionId: string, value: ResponseValue) {
    setValues((current) => ({ ...current, [criterionId]: value }));
    setDirty((current) => new Set(current).add(criterionId));
    setErrors((current) => {
      const next = { ...current };
      delete next[criterionId];
      return next;
    });
    setSaveStatus((current) => (current === "conflict" ? current : "idle"));
  }

  async function reject(reason: string, comment: string | null) {
    setRejecting(true);
    setMessage("");
    try {
      const current = evaluationRef.current;
      const rejected = await apiRequest<Evaluation>(`/annotator/evaluations/${current.id}/reject`, {
        method: "POST",
        body: JSON.stringify({
          version: current.version,
          rejection_reason: reason,
          additional_comment: comment,
        }),
      });
      setEvaluation(rejected);
      setValues(valuesFromEvaluation(rejected));
      setDirty(new Set());
      setRejectOpen(false);
      setMessage("Task rejected and evaluation locked.");
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Rejection failed. Please try again.");
    } finally {
      setRejecting(false);
    }
  }

  async function resetDraft() {
    if (!window.confirm("Clear all saved and unsaved responses for this evaluation?")) return;
    const current = evaluationRef.current;
    try {
      const reset = await apiRequest<Evaluation>(`/annotator/evaluations/${current.id}/reset`, {
        method: "POST",
        body: JSON.stringify({ version: current.version }),
      });
      setEvaluation(reset);
      setValues({});
      setDirty(new Set());
      setErrors({});
      setSaveStatus("saved");
      setMessage("Draft responses cleared.");
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Unable to reset this draft.");
    }
  }

  const terminal = ["submitted", "rejected"].includes(evaluation.status);
  const saveLabel =
    saveStatus === "saving"
      ? "Saving…"
      : saveStatus === "saved"
        ? "Saved"
        : saveStatus === "failed"
          ? "Save failed"
          : saveStatus === "conflict"
            ? "Save conflict"
            : dirty.size
              ? "Unsaved changes"
              : "Saved";

  return (
    <div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2" data-testid="evaluation-layout">
        <aside className="min-w-0 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:overflow-y-auto lg:pr-2">
          <MediaViewer media={evaluation.media} />
        </aside>
        <main className="min-w-0 space-y-5">
          <header>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-sm text-sky-400">{evaluation.rubric.name} · v{evaluation.rubric_version}</p>
                <h2 className="mt-1 text-2xl font-semibold">{evaluation.task.external_id}</h2>
              </div>
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <span aria-live="polite">{saveLabel}</span>
                <button className="rounded border border-slate-700 px-2 py-1" onClick={() => setShortcutsOpen(true)} type="button">
                  Shortcuts
                </button>
              </div>
            </div>
            {terminal ? (
              <p className="mt-4 rounded-lg border border-emerald-900 bg-emerald-950/30 p-3 text-sm text-emerald-200" role="status">
                This evaluation is {displayLabel(evaluation.status).toLowerCase()} and read-only.
                {evaluation.submitted_at || evaluation.rejected_at
                  ? ` ${formatDateTime(evaluation.submitted_at || evaluation.rejected_at)}`
                  : ""}
              </p>
            ) : null}
          </header>
          <InstructionPanel instructions={evaluation.rubric.instructions} rubricId={evaluation.rubric.id} />
          <ReviewFeedback evaluation={evaluation} />
          {message ? <p className="rounded-lg border border-slate-700 bg-slate-900 p-3 text-sm" role="status">{message}</p> : null}
          {Object.keys(errors).length ? (
            <div className="rounded-lg border border-rose-900 bg-rose-950/30 p-4 text-sm text-rose-200" role="alert">
              {Object.keys(errors).length} field{Object.keys(errors).length === 1 ? "" : "s"} need attention.
            </div>
          ) : null}
          <DynamicRubricForm
            criteria={evaluation.rubric.criteria}
            disabled={terminal}
            errors={errors}
            onChange={updateValue}
            values={values}
          />
          {!terminal ? (
            <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 bg-slate-950/95 py-4 backdrop-blur">
              <div className="flex gap-2">
                <button
                  className="rounded-lg border border-rose-700 px-4 py-2 font-medium text-rose-200 disabled:opacity-40"
                  disabled={!evaluation.rubric.instructions.rejection_reasons.length}
                  onClick={() => setRejectOpen(true)}
                  type="button"
                >
                  Reject
                </button>
                <button className="rounded-lg border border-slate-700 px-4 py-2" onClick={resetDraft} type="button">
                  Reset
                </button>
              </div>
              <div className="flex gap-2">
                <button
                  className="rounded-lg border border-slate-700 px-4 py-2 disabled:opacity-50"
                  disabled={!dirty.size || saveStatus === "saving"}
                  onClick={() => void saveDirty().catch(() => undefined)}
                  type="button"
                >
                  Save
                </button>
                <button
                  className="rounded-lg bg-sky-500 px-5 py-2 font-semibold text-slate-950 disabled:opacity-50"
                  disabled={submitting || saveStatus === "saving" || saveStatus === "conflict"}
                  onClick={() => void submitEvaluation()}
                  type="button"
                >
                  {submitting ? "Submitting…" : "Submit evaluation"}
                </button>
              </div>
            </div>
          ) : null}
        </main>
      </div>
      <TaskNavigation dirty={dirty.size > 0} navigation={navigation} />
      {rejectOpen ? (
        <RejectDialog
          busy={rejecting}
          onClose={() => setRejectOpen(false)}
          onConfirm={reject}
          reasons={evaluation.rubric.instructions.rejection_reasons}
        />
      ) : null}
      {shortcutsOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4" onClick={() => setShortcutsOpen(false)}>
          <section aria-labelledby="shortcut-title" aria-modal="true" className="w-full max-w-md rounded-xl border border-slate-700 bg-slate-950 p-6" onClick={(event) => event.stopPropagation()} role="dialog">
            <h2 className="text-lg font-semibold" id="shortcut-title">Keyboard shortcuts</h2>
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              <dt>1–5</dt><dd>Choose a focused numeric rating</dd>
              <dt>Tab / Shift+Tab</dt><dd>Move between fields</dd>
              <dt>Ctrl/⌘ + S</dt><dd>Save now</dd>
              <dt>Ctrl/⌘ + Enter</dt><dd>Submit</dd>
              <dt>R</dt><dd>Open Reject outside text fields</dd>
              <dt>Escape</dt><dd>Close a dialog</dd>
            </dl>
            <button className="mt-6 rounded-lg border border-slate-700 px-4 py-2" onClick={() => setShortcutsOpen(false)} type="button">Close</button>
          </section>
        </div>
      ) : null}
    </div>
  );
}

export function ReadOnlyEvaluationDetail({
  evaluation,
}: {
  evaluation: Evaluation & Partial<Pick<AdminEvaluationDetail, "project_name" | "batch_name" | "annotator_display_name" | "annotator_username" | "audit_events">>;
}) {
  const values = valuesFromEvaluation(evaluation);
  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-sky-400">Read-only evaluation · {displayLabel(evaluation.status)}</p>
          <h2 className="mt-1 text-2xl font-semibold">{evaluation.task.external_id}</h2>
          <p className="mt-1 text-sm text-slate-400">{evaluation.project_name ? `${evaluation.project_name} · ` : ""}Annotator: {userIdentity({ display_name: evaluation.annotator_display_name, username: evaluation.annotator_username }, { includeUsername: true })} · {evaluation.batch_name ?? "No batch"} · Rubric v{evaluation.rubric_version}</p>
        </div>
        <p className="text-sm text-slate-400">
          {evaluation.submitted_at || evaluation.rejected_at
            ? formatDateTime(evaluation.submitted_at || evaluation.rejected_at)
            : "In progress"}
        </p>
      </header>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2" data-testid="admin-evaluation-detail">
        <MediaViewer media={evaluation.media} />
        <div className="space-y-5">
          <InstructionPanel instructions={evaluation.rubric.instructions} rubricId={evaluation.rubric.id} />
          <ReviewFeedback evaluation={evaluation} />
          {evaluation.rejection ? (
            <section className="rounded-xl border border-rose-900 bg-rose-950/30 p-4">
              <h3 className="font-semibold">Rejection</h3>
              <p className="mt-2 text-sm">{evaluation.rejection.rejection_reason}</p>
              {evaluation.rejection.additional_comment ? <p className="mt-2 text-sm text-slate-300">{evaluation.rejection.additional_comment}</p> : null}
            </section>
          ) : null}
          <DynamicRubricForm criteria={evaluation.rubric.criteria} disabled values={values} />
        </div>
      </div>
      <section>
        <h3 className="font-semibold">Audit history</h3>
        <ol className="mt-3 space-y-2 text-sm text-slate-300">
          {(evaluation.audit_events || []).map((event, index) => (
            <li className="rounded-lg border border-slate-800 p-3" key={`${event.event_type}-${index}`}>
              {event.actor_display_name ?? "System"} · {displayLabel(event.event_type)} · {formatDateTime(event.created_at)}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
