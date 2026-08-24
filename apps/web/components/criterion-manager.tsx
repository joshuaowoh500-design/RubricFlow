"use client";

import type { CriterionType, RubricCriterion } from "@rubricflow/types";
import { FormEvent, useEffect, useState } from "react";

import { apiRequest } from "../lib/auth";
import { displayLabel } from "../lib/display";
import {
  criterionEditorValue,
  criterionPayload,
  type CriterionEditorValue,
  type FieldErrors,
  validateCriterion,
} from "../lib/rubric-validation";
import { EmptyState } from "./request-state";

const criterionTypes: { value: CriterionType; label: string }[] = [
  { value: "numeric_score", label: "Numeric score" },
  { value: "single_select", label: "Single select" },
  { value: "multi_select", label: "Multi-select" },
  { value: "boolean", label: "Yes / No" },
  { value: "text", label: "Text" },
  { value: "rejection_reason", label: "Rejection reason" },
];

function FieldError({ error, id }: { error?: string; id: string }) {
  return error ? (
    <p className="mt-1 text-sm text-rose-300" id={id} role="alert">
      {error}
    </p>
  ) : null;
}

function nextType(
  current: CriterionEditorValue,
  criterionType: CriterionType,
): CriterionEditorValue {
  const select = criterionType === "single_select" || criterionType === "multi_select";
  return {
    ...current,
    criterionType,
    minimumScore: criterionType === "numeric_score" ? current.minimumScore : "",
    maximumScore: criterionType === "numeric_score" ? current.maximumScore : "",
    options: select ? current.options : [],
    commentRequiredOptions: select ? current.commentRequiredOptions : [],
    exclusiveOptions:
      criterionType === "multi_select" ? current.exclusiveOptions : [],
    maxSelected: criterionType === "multi_select" ? current.maxSelected : "",
    isFinalRationale: criterionType === "text" ? current.isFinalRationale : false,
    renderAs:
      select || criterionType === "rejection_reason" ? current.renderAs : "",
  };
}

function CriterionEditor({
  value,
  errors,
  editing,
  busy,
  onCancel,
  onChange,
  onSubmit,
}: {
  value: CriterionEditorValue;
  errors: FieldErrors;
  editing: boolean;
  busy: boolean;
  onCancel: () => void;
  onChange: (value: CriterionEditorValue) => void;
  onSubmit: (event: FormEvent) => void;
}) {
  const select =
    value.criterionType === "single_select" || value.criterionType === "multi_select";
  const set = <K extends keyof CriterionEditorValue>(
    key: K,
    next: CriterionEditorValue[K],
  ) => onChange({ ...value, [key]: next });

  function changeOption(index: number, option: string) {
    const previous = value.options[index];
    const options = value.options.map((item, itemIndex) =>
      itemIndex === index ? option : item,
    );
    const replace = (items: string[]) =>
      items.map((item) => (item === previous ? option : item));
    onChange({
      ...value,
      options,
      commentRequiredOptions: replace(value.commentRequiredOptions),
      exclusiveOptions: replace(value.exclusiveOptions),
    });
  }

  function removeOption(index: number) {
    const removed = value.options[index];
    onChange({
      ...value,
      options: value.options.filter((_, itemIndex) => itemIndex !== index),
      commentRequiredOptions: value.commentRequiredOptions.filter(
        (item) => item !== removed,
      ),
      exclusiveOptions: value.exclusiveOptions.filter((item) => item !== removed),
    });
  }

  function toggleOptionRule(
    key: "commentRequiredOptions" | "exclusiveOptions",
    option: string,
    checked: boolean,
  ) {
    set(
      key,
      checked ? [...value[key], option] : value[key].filter((item) => item !== option),
    );
  }

  return (
    <form
      className="space-y-5 rounded-xl border border-sky-900/60 bg-slate-950/40 p-5"
      onSubmit={onSubmit}
    >
      <div>
        <h4 className="font-semibold">{editing ? "Edit criterion" : "Add criterion"}</h4>
        <p className="mt-1 text-sm text-slate-400">
          Configure the field exactly as Annotators will receive it.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <label className="text-sm text-slate-300">
          Criterion title
          <input
            aria-describedby={errors.name ? "criterion-name-error" : undefined}
            aria-invalid={Boolean(errors.name)}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            maxLength={160}
            onChange={(event) => set("name", event.target.value)}
            value={value.name}
          />
          <FieldError error={errors.name} id="criterion-name-error" />
        </label>
        <label className="text-sm text-slate-300">
          Criterion type
          <select
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              onChange(nextType(value, event.target.value as CriterionType))
            }
            value={value.criterionType}
          >
            {criterionTypes.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <label className="block text-sm text-slate-300">
        Criterion description
        <textarea
          aria-describedby={errors.description ? "criterion-description-error" : undefined}
          aria-invalid={Boolean(errors.description)}
          className="mt-2 min-h-24 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
          maxLength={5_000}
          onChange={(event) => set("description", event.target.value)}
          value={value.description}
        />
        <FieldError error={errors.description} id="criterion-description-error" />
      </label>

      <label className="block text-sm text-slate-300">
        Helper text
        <textarea
          aria-describedby={errors.helperText ? "criterion-helper-error" : undefined}
          aria-invalid={Boolean(errors.helperText)}
          className="mt-2 min-h-20 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
          maxLength={2_000}
          onChange={(event) => set("helperText", event.target.value)}
          value={value.helperText}
        />
        <FieldError error={errors.helperText} id="criterion-helper-error" />
      </label>

      <label className="flex items-center gap-3 text-sm text-slate-200">
        <input
          checked={value.isRequired}
          onChange={(event) => set("isRequired", event.target.checked)}
          type="checkbox"
        />
        Response is required
      </label>

      {value.criterionType === "numeric_score" ? (
        <div className="grid gap-4 md:grid-cols-2">
          <label className="text-sm text-slate-300">
            Numeric minimum
            <input
              aria-describedby={errors.minimumScore ? "minimum-score-error" : undefined}
              aria-invalid={Boolean(errors.minimumScore)}
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => set("minimumScore", event.target.value)}
              step="1"
              type="number"
              value={value.minimumScore}
            />
            <FieldError error={errors.minimumScore} id="minimum-score-error" />
          </label>
          <label className="text-sm text-slate-300">
            Numeric maximum
            <input
              aria-describedby={errors.maximumScore ? "maximum-score-error" : undefined}
              aria-invalid={Boolean(errors.maximumScore)}
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) => set("maximumScore", event.target.value)}
              step="1"
              type="number"
              value={value.maximumScore}
            />
            <FieldError error={errors.maximumScore} id="maximum-score-error" />
          </label>
        </div>
      ) : null}

      {select ? (
        <fieldset className="space-y-3">
          <legend className="font-medium text-slate-200">Options</legend>
          <p className="text-sm text-slate-400">
            Mark options that require a supporting comment. Multi-select criteria may
            also define mutually exclusive options.
          </p>
          {value.options.map((option, index) => (
            <div
              className="rounded-lg border border-slate-800 p-3"
              key={index}
            >
              <div className="flex gap-2">
                <label className="flex-1 text-sm text-slate-300">
                  Option {index + 1}
                  <input
                    aria-describedby={
                      errors[`options.${index}`] ? `option-${index}-error` : undefined
                    }
                    aria-invalid={Boolean(errors[`options.${index}`])}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                    onChange={(event) => changeOption(index, event.target.value)}
                    value={option}
                  />
                </label>
                <button
                  className="self-end rounded-lg border border-rose-900 px-3 py-2 text-sm text-rose-200"
                  onClick={() => removeOption(index)}
                  type="button"
                >
                  Remove
                </button>
              </div>
              <FieldError error={errors[`options.${index}`]} id={`option-${index}-error`} />
              <div className="mt-3 flex flex-wrap gap-4">
                <label className="flex items-center gap-2 text-sm text-slate-300">
                  <input
                    checked={value.commentRequiredOptions.includes(option)}
                    disabled={!option}
                    onChange={(event) =>
                      toggleOptionRule(
                        "commentRequiredOptions",
                        option,
                        event.target.checked,
                      )
                    }
                    type="checkbox"
                  />
                  Supporting comment required
                </label>
                {value.criterionType === "multi_select" ? (
                  <label className="flex items-center gap-2 text-sm text-slate-300">
                    <input
                      checked={value.exclusiveOptions.includes(option)}
                      disabled={!option}
                      onChange={(event) =>
                        toggleOptionRule("exclusiveOptions", option, event.target.checked)
                      }
                      type="checkbox"
                    />
                    Exclusive option
                  </label>
                ) : null}
              </div>
            </div>
          ))}
          <button
            className="rounded-lg border border-slate-700 px-3 py-2 text-sm"
            onClick={() => set("options", [...value.options, ""])}
            type="button"
          >
            Add option
          </button>
          <FieldError error={errors.options} id="criterion-options-error" />
          <FieldError
            error={errors.commentRequiredOptions}
            id="criterion-comments-error"
          />
          <FieldError error={errors.exclusiveOptions} id="criterion-exclusive-error" />
        </fieldset>
      ) : null}

      {value.criterionType === "multi_select" ? (
        <label className="block max-w-sm text-sm text-slate-300">
          Maximum selections (optional)
          <input
            aria-describedby={errors.maxSelected ? "max-selected-error" : undefined}
            aria-invalid={Boolean(errors.maxSelected)}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            min="1"
            onChange={(event) => set("maxSelected", event.target.value)}
            step="1"
            type="number"
            value={value.maxSelected}
          />
          <FieldError error={errors.maxSelected} id="max-selected-error" />
        </label>
      ) : null}

      {select || value.criterionType === "rejection_reason" ? (
        <label className="block max-w-sm text-sm text-slate-300">
          Display style
          <select
            aria-describedby={errors.renderAs ? "render-as-error" : undefined}
            aria-invalid={Boolean(errors.renderAs)}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
            onChange={(event) =>
              set("renderAs", event.target.value as CriterionEditorValue["renderAs"])
            }
            value={value.renderAs}
          >
            <option value="">Automatic</option>
            <option value="normal">Normal field</option>
            {select ? <option value="dropdown">Dropdown</option> : null}
            {select ? <option value="radio">Radio choices</option> : null}
            {select ? <option value="buttons">Buttons</option> : null}
          </select>
          <FieldError error={errors.renderAs} id="render-as-error" />
        </label>
      ) : null}

      {value.criterionType === "text" ? (
        <label className="flex items-start gap-3 text-sm text-slate-200">
          <input
            checked={value.isFinalRationale}
            className="mt-1"
            onChange={(event) => set("isFinalRationale", event.target.checked)}
            type="checkbox"
          />
          <span>
            Final rationale
            <span className="mt-1 block text-xs text-slate-400">
              Final rationale fields are always required at submission.
            </span>
          </span>
        </label>
      ) : null}
      <FieldError error={errors.isFinalRationale} id="final-rationale-error" />

      <label className="block max-w-sm text-sm text-slate-300">
        Maximum text or supporting comment length
        <input
          aria-describedby={errors.maxLength ? "max-length-error" : undefined}
          aria-invalid={Boolean(errors.maxLength)}
          className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
          max="50000"
          min="1"
          onChange={(event) => set("maxLength", event.target.value)}
          step="1"
          type="number"
          value={value.maxLength}
        />
        <FieldError error={errors.maxLength} id="max-length-error" />
      </label>

      <div className="flex flex-wrap gap-3">
        <button
          aria-busy={busy}
          className="rounded-lg bg-sky-500 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
          disabled={busy}
        >
          {busy ? "Saving…" : editing ? "Save criterion" : "Add criterion"}
        </button>
        {editing ? (
          <button
            className="rounded-lg border border-slate-700 px-4 py-2"
            disabled={busy}
            onClick={onCancel}
            type="button"
          >
            Cancel
          </button>
        ) : null}
      </div>
    </form>
  );
}

export function CriterionManager({
  projectId,
  rubricId,
  initialCriteria,
  onCriteriaChange,
  onDirtyChange,
}: {
  projectId: string;
  rubricId: string;
  initialCriteria: RubricCriterion[];
  onCriteriaChange?: (criteria: RubricCriterion[]) => void;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const [criteria, setCriteria] = useState(
    [...initialCriteria].sort((left, right) => left.display_order - right.display_order),
  );
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<CriterionEditorValue>(
    criterionEditorValue(undefined, initialCriteria.length),
  );
  const [errors, setErrors] = useState<FieldErrors>({});
  const [requestError, setRequestError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);

  useEffect(() => onDirtyChange?.(dirty), [dirty, onDirtyChange]);

  function updateCriteria(next: RubricCriterion[]) {
    const ordered = [...next].sort(
      (left, right) => left.display_order - right.display_order,
    );
    setCriteria(ordered);
    onCriteriaChange?.(ordered);
  }

  function updateForm(value: CriterionEditorValue) {
    setForm(value);
    setDirty(true);
    setErrors({});
  }

  function resetEditor() {
    setEditingId(null);
    setForm(criterionEditorValue(undefined, criteria.length));
    setErrors({});
    setDirty(false);
  }

  function edit(criterion: RubricCriterion) {
    setEditingId(criterion.id);
    setForm(criterionEditorValue(criterion));
    setErrors({});
    setRequestError("");
    setDirty(false);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    const validation = validateCriterion(form);
    if (
      form.isFinalRationale &&
      criteria.some(
        (criterion) =>
          criterion.id !== editingId && criterion.configuration.is_final_rationale,
      )
    ) {
      validation.isFinalRationale =
        "This rubric already has a final rationale criterion.";
    }
    if (Object.keys(validation).length) {
      setErrors(validation);
      return;
    }
    setBusy(true);
    setRequestError("");
    try {
      const body = criterionPayload(form);
      const criterion = await apiRequest<RubricCriterion>(
        editingId
          ? `/admin/projects/${projectId}/rubrics/${rubricId}/criteria/${editingId}`
          : `/admin/projects/${projectId}/rubrics/${rubricId}/criteria`,
        {
          method: editingId ? "PATCH" : "POST",
          body: JSON.stringify(
            editingId ? body : { ...body, display_order: criteria.length },
          ),
        },
      );
      updateCriteria(
        editingId
          ? criteria.map((item) => (item.id === criterion.id ? criterion : item))
          : [...criteria, criterion],
      );
      setEditingId(null);
      setForm(criterionEditorValue(undefined, criteria.length + (editingId ? 0 : 1)));
      setDirty(false);
      setErrors({});
    } catch (cause) {
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to save criterion.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function move(index: number, offset: number) {
    const destination = index + offset;
    if (destination < 0 || destination >= criteria.length) return;
    const previous = criteria;
    const reordered = [...criteria];
    [reordered[index], reordered[destination]] = [
      reordered[destination],
      reordered[index],
    ];
    updateCriteria(
      reordered.map((criterion, displayOrder) => ({
        ...criterion,
        display_order: displayOrder,
      })),
    );
    setRequestError("");
    try {
      const saved = await apiRequest<RubricCriterion[]>(
        `/admin/projects/${projectId}/rubrics/${rubricId}/criteria/reorder`,
        {
          method: "POST",
          body: JSON.stringify({
            criterion_ids: reordered.map((criterion) => criterion.id),
          }),
        },
      );
      updateCriteria(saved);
    } catch (cause) {
      updateCriteria(previous);
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to reorder criteria.",
      );
    }
  }

  async function remove(criterionId: string) {
    setBusy(true);
    setRequestError("");
    try {
      await apiRequest(
        `/admin/projects/${projectId}/rubrics/${rubricId}/criteria/${criterionId}`,
        { method: "DELETE" },
      );
      updateCriteria(
        criteria
          .filter((criterion) => criterion.id !== criterionId)
          .map((criterion, displayOrder) => ({ ...criterion, display_order: displayOrder })),
      );
      if (editingId === criterionId) resetEditor();
      setDeleteTarget(null);
    } catch (cause) {
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to delete criterion.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section aria-labelledby="criteria-heading">
        <div className="flex items-end justify-between gap-3">
          <div>
            <h3 className="text-lg font-semibold" id="criteria-heading">
              Criteria
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              Edit, delete, and reorder the fields used during evaluation.
            </p>
          </div>
          <span className="text-sm text-slate-400">{criteria.length} total</span>
        </div>
        {criteria.length ? (
          <ol className="mt-4 space-y-3">
            {criteria.map((criterion, index) => (
              <li
                className="rounded-lg border border-slate-800 bg-slate-900/40 p-4"
                key={criterion.id}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold">
                      <span className="mr-2 text-slate-500">{index + 1}.</span>
                      {criterion.name}
                    </p>
                    <p className="mt-1 text-sm text-slate-400">
                      {displayLabel(criterion.criterion_type)} ·{" "}
                      {criterion.is_required ? "Required" : "Optional"}
                    </p>
                    {criterion.description ? (
                      <p className="mt-2 text-sm text-slate-300">
                        {criterion.description}
                      </p>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      aria-label={`Move ${criterion.name} up`}
                      className="rounded border border-slate-700 px-2 py-1 disabled:opacity-40"
                      disabled={index === 0 || busy}
                      onClick={() => void move(index, -1)}
                      type="button"
                    >
                      ↑
                    </button>
                    <button
                      aria-label={`Move ${criterion.name} down`}
                      className="rounded border border-slate-700 px-2 py-1 disabled:opacity-40"
                      disabled={index === criteria.length - 1 || busy}
                      onClick={() => void move(index, 1)}
                      type="button"
                    >
                      ↓
                    </button>
                    <button
                      className="rounded border border-slate-700 px-3 py-1 text-sm"
                      disabled={busy}
                      onClick={() => edit(criterion)}
                      type="button"
                    >
                      Edit
                    </button>
                    <button
                      className="rounded border border-rose-900 px-3 py-1 text-sm text-rose-200"
                      disabled={busy}
                      onClick={() => setDeleteTarget(criterion.id)}
                      type="button"
                    >
                      Delete
                    </button>
                  </div>
                </div>
                {deleteTarget === criterion.id ? (
                  <div
                    className="mt-4 rounded-lg bg-rose-950/40 p-3 text-sm"
                    role="alertdialog"
                  >
                    <p>Delete “{criterion.name}”? This cannot be undone.</p>
                    <div className="mt-3 flex gap-2">
                      <button
                        className="rounded bg-rose-400 px-3 py-2 font-semibold text-slate-950"
                        onClick={() => void remove(criterion.id)}
                        type="button"
                      >
                        Confirm delete
                      </button>
                      <button
                        className="rounded border border-slate-700 px-3 py-2"
                        onClick={() => setDeleteTarget(null)}
                        type="button"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : null}
              </li>
            ))}
          </ol>
        ) : (
          <div className="mt-4">
            <EmptyState
              title="No criteria"
              detail="Add the first criterion to this rubric."
            />
          </div>
        )}
      </section>

      <CriterionEditor
        busy={busy}
        editing={editingId !== null}
        errors={errors}
        onCancel={resetEditor}
        onChange={updateForm}
        onSubmit={save}
        value={form}
      />
      {requestError ? (
        <p className="text-sm text-rose-300" role="alert">
          {requestError}
        </p>
      ) : null}
    </div>
  );
}
