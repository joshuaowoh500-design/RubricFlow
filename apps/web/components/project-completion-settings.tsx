"use client";

import type { CompletionPolicy, Project } from "@rubricflow/types";
import { FormEvent, useState } from "react";

type Props = {
  project: Project;
  disabled?: boolean;
  onSave: (settings: {
    required_annotations_per_task: number;
    review_required: boolean;
    completion_policy: CompletionPolicy;
    rejected_evaluations_count_as_valid: boolean;
  }) => Promise<Project>;
  onChange: (project: Project) => void;
};

export function ProjectCompletionSettings({
  project,
  disabled = false,
  onSave,
  onChange,
}: Props) {
  const [required, setRequired] = useState(String(project.required_annotations_per_task));
  const [reviewRequired, setReviewRequired] = useState(project.review_required);
  const [policy, setPolicy] = useState<CompletionPolicy>(project.completion_policy);
  const [rejectedCounts, setRejectedCounts] = useState(
    project.rejected_evaluations_count_as_valid,
  );
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const count = Number(required);
    if (!Number.isInteger(count) || count < 1) {
      setError("Required annotations must be at least 1.");
      setSaved(false);
      return;
    }
    setError("");
    setSaved(false);
    setSaving(true);
    try {
      const updated = await onSave({
        required_annotations_per_task: count,
        review_required: reviewRequired,
        completion_policy: policy,
        rejected_evaluations_count_as_valid: rejectedCounts,
      });
      onChange(updated);
      setSaved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save project settings.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      className="mt-8 max-w-xl space-y-4 rounded-xl border border-slate-800 p-5"
      noValidate
      onSubmit={submit}
    >
      <div>
        <h3 className="font-semibold">Annotation completion</h3>
        <p className="mt-1 text-sm text-slate-400">
          Configure when annotated tasks advance to review or completion.
        </p>
      </div>
      <label className="block text-sm text-slate-300">
        Required annotations per task
        <input
          aria-label="Required annotations per task"
          className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          disabled={saving || disabled}
          min="1"
          onChange={(event) => setRequired(event.target.value)}
          type="number"
          value={required}
        />
      </label>
      <label className="block text-sm text-slate-300">
        Completion policy
        <select
          aria-label="Completion policy"
          className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          disabled={saving || disabled}
          onChange={(event) => setPolicy(event.target.value as CompletionPolicy)}
          value={policy}
        >
          <option value="all_assigned">All assigned</option>
          <option value="minimum_required">Minimum required</option>
          <option value="first_valid_submission">First valid submission</option>
        </select>
      </label>
      <label className="flex items-center gap-2 text-sm text-slate-300">
        <input
          checked={reviewRequired}
          disabled={saving || disabled}
          onChange={(event) => setReviewRequired(event.target.checked)}
          type="checkbox"
        />
        Review required
      </label>
      <label className="flex items-center gap-2 text-sm text-slate-300">
        <input
          checked={rejectedCounts}
          disabled={saving || disabled}
          onChange={(event) => setRejectedCounts(event.target.checked)}
          type="checkbox"
        />
        Count rejected evaluations as valid annotations
      </label>
      {error ? <p className="text-sm text-rose-300" role="alert">{error}</p> : null}
      {saved ? <p className="text-sm text-emerald-300" role="status">Settings saved.</p> : null}
      <button
        aria-busy={saving}
        className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
        disabled={saving || disabled}
      >
        {saving
          ? "Saving settings…"
          : disabled
            ? "Settings locked"
            : "Save completion settings"}
      </button>
    </form>
  );
}
