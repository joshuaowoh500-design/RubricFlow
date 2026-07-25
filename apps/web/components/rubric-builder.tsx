"use client";

import type {
  RejectionReasonSnapshot,
  Rubric,
  RubricCriterion,
} from "@rubricflow/types";
import { FormEvent, useState } from "react";

import { apiRequest } from "../lib/auth";
import {
  type FieldErrors,
  rubricEditorValue,
  rubricPayload,
  validateRubric,
  validateRubricForPublish,
} from "../lib/rubric-validation";
import { CriterionManager } from "./criterion-manager";

function FieldError({ error, id }: { error?: string; id: string }) {
  return error ? (
    <p className="mt-1 text-sm text-rose-300" id={id} role="alert">
      {error}
    </p>
  ) : null;
}

export function RubricBuilder({
  projectId,
  rubric,
  initialCriteria,
  onRubricChanged,
  onPublish,
  onCreateVersion,
}: {
  projectId: string;
  rubric: Rubric;
  initialCriteria: RubricCriterion[];
  onRubricChanged: (rubric: Rubric) => void;
  onPublish: () => Promise<void>;
  onCreateVersion: () => Promise<void>;
}) {
  const [value, setValue] = useState(() => rubricEditorValue(rubric));
  const [criteria, setCriteria] = useState(initialCriteria);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [requestError, setRequestError] = useState("");
  const [dirty, setDirty] = useState(false);
  const [criteriaDirty, setCriteriaDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [creatingVersion, setCreatingVersion] = useState(false);

  function update<K extends keyof typeof value>(key: K, next: (typeof value)[K]) {
    setValue((current) => ({ ...current, [key]: next }));
    setDirty(true);
    setErrors({});
  }

  function updateReason(
    index: number,
    next: Partial<RejectionReasonSnapshot>,
  ) {
    update(
      "rejectionReasons",
      value.rejectionReasons.map((reason, reasonIndex) =>
        reasonIndex === index ? { ...reason, ...next } : reason,
      ),
    );
  }

  function removeReason(index: number) {
    update(
      "rejectionReasons",
      value.rejectionReasons.filter((_, reasonIndex) => reasonIndex !== index),
    );
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    const validation = validateRubric(value);
    if (Object.keys(validation).length) {
      setErrors(validation);
      return;
    }
    setSaving(true);
    setRequestError("");
    try {
      const updated = await apiRequest<Rubric>(
        `/admin/projects/${projectId}/rubrics/${rubric.id}`,
        { method: "PATCH", body: JSON.stringify(rubricPayload(value)) },
      );
      onRubricChanged(updated);
      setDirty(false);
      setErrors({});
    } catch (cause) {
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to save rubric details.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function publish() {
    setRequestError("");
    if (dirty || criteriaDirty) {
      setErrors({
        unsaved:
          "Save or cancel all rubric and criterion changes before publishing.",
      });
      return;
    }
    const validation = validateRubricForPublish(value, criteria);
    if (Object.keys(validation).length) {
      setErrors(validation);
      return;
    }
    setPublishing(true);
    try {
      await onPublish();
    } catch (cause) {
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to publish rubric.",
      );
    } finally {
      setPublishing(false);
    }
  }

  async function createVersion() {
    if (dirty || criteriaDirty) {
      setErrors({
        unsaved:
          "Save or cancel all rubric and criterion changes before creating a version.",
      });
      return;
    }
    setCreatingVersion(true);
    setRequestError("");
    try {
      await onCreateVersion();
    } catch (cause) {
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to create rubric version.",
      );
    } finally {
      setCreatingVersion(false);
    }
  }

  const publishErrors = Object.entries(errors).filter(
    ([key]) => key === "criteria" || key === "finalRationale" || key.startsWith("criterion."),
  );

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-800 bg-slate-900/30 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold">
              Rubric details · v{rubric.version}
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              Draft rubric · changes remain editable until publication.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              aria-busy={publishing}
              className="rounded-lg bg-emerald-400 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
              disabled={publishing || saving || creatingVersion}
              onClick={() => void publish()}
              type="button"
            >
              {publishing ? "Publishing…" : "Publish draft"}
            </button>
            <button
              aria-busy={creatingVersion}
              className="rounded-lg border border-slate-700 px-4 py-2 disabled:opacity-50"
              disabled={publishing || saving || creatingVersion}
              onClick={() => void createVersion()}
              type="button"
            >
              {creatingVersion ? "Creating version…" : "Create new version"}
            </button>
          </div>
        </div>
        <FieldError error={errors.unsaved} id="rubric-unsaved-error" />
        {publishErrors.length ? (
          <div
            className="mt-4 rounded-lg border border-rose-900 bg-rose-950/30 p-4"
            role="alert"
          >
            <p className="font-semibold text-rose-200">
              Resolve these issues before publishing:
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-rose-200">
              {publishErrors.map(([key, message]) => (
                <li key={key}>{message}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>

      <form
        className="space-y-5 rounded-xl border border-slate-800 p-5"
        onSubmit={save}
      >
        <div>
          <h3 className="text-lg font-semibold">Rubric-level settings</h3>
          <p className="mt-1 text-sm text-slate-400">
            Configure evaluation instructions, playback guidance, and task rejection
            reasons.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <label className="text-sm text-slate-300">
            Rubric name
            <input
              aria-describedby={errors.name ? "rubric-name-error" : undefined}
              aria-invalid={Boolean(errors.name)}
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              maxLength={160}
              onChange={(event) => update("name", event.target.value)}
              value={value.name}
            />
            <FieldError error={errors.name} id="rubric-name-error" />
          </label>
          <label className="text-sm text-slate-300">
            Instruction heading
            <input
              aria-describedby={
                errors.instructionTitle ? "instruction-title-error" : undefined
              }
              aria-invalid={Boolean(errors.instructionTitle)}
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              maxLength={200}
              onChange={(event) => update("instructionTitle", event.target.value)}
              value={value.instructionTitle}
            />
            <FieldError
              error={errors.instructionTitle}
              id="instruction-title-error"
            />
          </label>
        </div>

        <label className="block text-sm text-slate-300">
          Rubric description
          <textarea
            aria-describedby={errors.description ? "rubric-description-error" : undefined}
            aria-invalid={Boolean(errors.description)}
            className="mt-2 min-h-24 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
            maxLength={5_000}
            onChange={(event) => update("description", event.target.value)}
            value={value.description}
          />
          <FieldError error={errors.description} id="rubric-description-error" />
        </label>

        <label className="block text-sm text-slate-300">
          Evaluation instructions
          <textarea
            aria-describedby={errors.formattedText ? "formatted-text-error" : undefined}
            aria-invalid={Boolean(errors.formattedText)}
            className="mt-2 min-h-32 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
            maxLength={20_000}
            onChange={(event) => update("formattedText", event.target.value)}
            value={value.formattedText}
          />
          <FieldError error={errors.formattedText} id="formatted-text-error" />
        </label>

        <div className="grid gap-4 md:grid-cols-2">
          <label className="text-sm text-slate-300">
            Playback guidance
            <textarea
              aria-describedby={errors.playbackNotes ? "playback-notes-error" : undefined}
              aria-invalid={Boolean(errors.playbackNotes)}
              className="mt-2 min-h-28 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
              maxLength={5_000}
              onChange={(event) => update("playbackNotes", event.target.value)}
              value={value.playbackNotes}
            />
            <FieldError error={errors.playbackNotes} id="playback-notes-error" />
          </label>
          <label className="text-sm text-slate-300">
            Rejection guidance
            <textarea
              aria-describedby={
                errors.rejectionGuidance ? "rejection-guidance-error" : undefined
              }
              aria-invalid={Boolean(errors.rejectionGuidance)}
              className="mt-2 min-h-28 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
              maxLength={5_000}
              onChange={(event) => update("rejectionGuidance", event.target.value)}
              value={value.rejectionGuidance}
            />
            <FieldError
              error={errors.rejectionGuidance}
              id="rejection-guidance-error"
            />
          </label>
        </div>

        <fieldset className="space-y-3">
          <legend className="font-medium">Rejection reasons</legend>
          <p className="text-sm text-slate-400">
            These reasons appear in the Annotator rejection dialog.
          </p>
          {value.rejectionReasons.map((reason, index) => (
            <div
              className="grid gap-3 rounded-lg border border-slate-800 p-4 md:grid-cols-2"
              key={index}
            >
              <label className="text-sm text-slate-300">
                Reason value
                <input
                  aria-describedby={
                    errors[`rejectionReasons.${index}.value`]
                      ? `reason-${index}-value-error`
                      : undefined
                  }
                  aria-invalid={Boolean(errors[`rejectionReasons.${index}.value`])}
                  className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  maxLength={160}
                  onChange={(event) =>
                    updateReason(index, { value: event.target.value })
                  }
                  placeholder="missing_media"
                  value={reason.value}
                />
                <FieldError
                  error={errors[`rejectionReasons.${index}.value`]}
                  id={`reason-${index}-value-error`}
                />
              </label>
              <label className="text-sm text-slate-300">
                Display label
                <input
                  aria-describedby={
                    errors[`rejectionReasons.${index}.label`]
                      ? `reason-${index}-label-error`
                      : undefined
                  }
                  aria-invalid={Boolean(errors[`rejectionReasons.${index}.label`])}
                  className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  maxLength={160}
                  onChange={(event) =>
                    updateReason(index, { label: event.target.value })
                  }
                  placeholder="Required media is missing"
                  value={reason.label}
                />
                <FieldError
                  error={errors[`rejectionReasons.${index}.label`]}
                  id={`reason-${index}-label-error`}
                />
              </label>
              <label className="flex items-center gap-3 text-sm text-slate-300">
                <input
                  checked={reason.comment_required}
                  onChange={(event) =>
                    updateReason(index, { comment_required: event.target.checked })
                  }
                  type="checkbox"
                />
                Additional comment required
              </label>
              <button
                className="justify-self-start rounded-lg border border-rose-900 px-3 py-2 text-sm text-rose-200"
                onClick={() => removeReason(index)}
                type="button"
              >
                Remove reason
              </button>
            </div>
          ))}
          <button
            className="rounded-lg border border-slate-700 px-3 py-2 text-sm"
            onClick={() =>
              update("rejectionReasons", [
                ...value.rejectionReasons,
                { value: "", label: "", comment_required: false },
              ])
            }
            type="button"
          >
            Add rejection reason
          </button>
          <FieldError error={errors.rejectionReasons} id="rejection-reasons-error" />
        </fieldset>

        <button
          aria-busy={saving}
          className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
          disabled={saving}
        >
          {saving ? "Saving…" : "Save rubric settings"}
        </button>
      </form>

      <CriterionManager
        initialCriteria={criteria}
        onCriteriaChange={setCriteria}
        onDirtyChange={setCriteriaDirty}
        projectId={projectId}
        rubricId={rubric.id}
      />

      {requestError ? (
        <p className="rounded-lg border border-rose-900 bg-rose-950/30 p-3 text-sm text-rose-200" role="alert">
          {requestError}
        </p>
      ) : null}
    </div>
  );
}
