"use client";

import type { CriterionSnapshot, ResponseValue } from "@rubricflow/types";

export type EvaluationValues = Record<string, ResponseValue>;

export function emptyResponse(): ResponseValue {
  return {
    numeric_value: null,
    boolean_value: null,
    text_value: null,
    selected_options: null,
  };
}

export function DynamicRubricForm({
  criteria,
  disabled = false,
  errors = {},
  onChange,
  values,
}: {
  criteria: CriterionSnapshot[];
  disabled?: boolean;
  errors?: Record<string, string>;
  onChange?: (criterionId: string, value: ResponseValue) => void;
  values: EvaluationValues;
}) {
  return (
    <div className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-900/40">
      {[...criteria]
        .sort((left, right) => left.display_order - right.display_order)
        .filter(
          (criterion) =>
            criterion.criterion_type !== "rejection_reason" || criterion.configuration.render_as === "normal",
        )
        .map((criterion, index) => (
          <CriterionField
            criterion={criterion}
            disabled={disabled}
            error={errors[criterion.id]}
            key={criterion.id}
            onChange={(value) => onChange?.(criterion.id, value)}
            position={index + 1}
            value={values[criterion.id] || emptyResponse()}
          />
        ))}
    </div>
  );
}

function CriterionField({
  criterion,
  disabled,
  error,
  onChange,
  position,
  value,
}: {
  criterion: CriterionSnapshot;
  disabled: boolean;
  error?: string;
  onChange: (value: ResponseValue) => void;
  position: number;
  value: ResponseValue;
}) {
  const fieldId = `criterion-${criterion.id}`;
  const errorId = `${fieldId}-error`;
  const required = criterion.is_required || criterion.configuration.is_final_rationale;
  const options = criterion.allowed_options || [];

  function selectMultiple(option: string, checked: boolean) {
    const selected = new Set(value.selected_options || []);
    if (checked) {
      if (criterion.configuration.exclusive_options.includes(option)) {
        selected.clear();
      } else {
        criterion.configuration.exclusive_options.forEach((exclusive) => selected.delete(exclusive));
      }
      selected.add(option);
    } else {
      selected.delete(option);
    }
    onChange({ ...value, selected_options: [...selected] });
  }

  const selectedRequiresComment = (value.selected_options || []).some((option) =>
    criterion.configuration.comment_required_options.includes(option),
  );

  return (
    <fieldset
      aria-describedby={error ? errorId : undefined}
      aria-invalid={Boolean(error)}
      className="scroll-mt-6 p-5"
      disabled={disabled}
      id={fieldId}
      onKeyDown={(event) => {
        if (criterion.criterion_type !== "numeric_score" || !/^[1-9]$/.test(event.key)) return;
        const score = Number(event.key);
        if (
          score >= (criterion.minimum_score ?? score) &&
          score <= (criterion.maximum_score ?? score)
        ) {
          onChange({ ...emptyResponse(), numeric_value: score });
        }
      }}
    >
      <legend className="w-full">
        <span className="text-xs text-slate-500">{position}</span>
        <span className="ml-2 font-semibold text-slate-100">{criterion.name}</span>
        {required ? <span className="ml-2 text-sm text-rose-300">Required</span> : null}
      </legend>
      {criterion.description ? <p className="mt-2 text-sm leading-6 text-slate-300">{criterion.description}</p> : null}
      {criterion.configuration.helper_text ? (
        <p className="mt-1 text-xs text-slate-400">{criterion.configuration.helper_text}</p>
      ) : null}
      <div className="mt-4">
        {criterion.criterion_type === "numeric_score" ? (
          <NumericField criterion={criterion} onChange={onChange} value={value} />
        ) : null}
        {criterion.criterion_type === "single_select" ? (
          criterion.configuration.render_as === "dropdown" || options.length > 7 ? (
            <select
              aria-label={criterion.name}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
              onChange={(event) =>
                onChange({ ...emptyResponse(), selected_options: event.target.value ? [event.target.value] : null })
              }
              value={value.selected_options?.[0] || ""}
            >
              <option value="">Choose an option</option>
              {options.map((option) => (
                <option key={option}>{option}</option>
              ))}
            </select>
          ) : (
            <div className="space-y-2">
              {options.map((option) => (
                <label className="flex items-start gap-3 rounded-lg border border-slate-800 px-3 py-2 hover:bg-slate-800/40" key={option}>
                  <input
                    checked={value.selected_options?.[0] === option}
                    className="mt-1"
                    name={criterion.id}
                    onChange={() => onChange({ ...emptyResponse(), selected_options: [option] })}
                    type="radio"
                  />
                  <span>{option}</span>
                </label>
              ))}
            </div>
          )
        ) : null}
        {criterion.criterion_type === "multi_select" ? (
          <div className="space-y-2">
            {options.map((option) => (
              <label className="flex items-start gap-3 rounded-lg border border-slate-800 px-3 py-2 hover:bg-slate-800/40" key={option}>
                <input
                  checked={value.selected_options?.includes(option) || false}
                  className="mt-1"
                  onChange={(event) => selectMultiple(option, event.target.checked)}
                  type="checkbox"
                />
                <span>{option}</span>
              </label>
            ))}
          </div>
        ) : null}
        {criterion.criterion_type === "boolean" ? (
          <div className="flex gap-3">
            {[true, false].map((option) => (
              <button
                aria-pressed={value.boolean_value === option}
                className={`rounded-lg border px-5 py-2 ${
                  value.boolean_value === option
                    ? "border-sky-400 bg-sky-500/20 text-sky-200"
                    : "border-slate-700 hover:bg-slate-800"
                }`}
                key={String(option)}
                onClick={() => onChange({ ...emptyResponse(), boolean_value: option })}
                type="button"
              >
                {option ? "Yes" : "No"}
              </button>
            ))}
          </div>
        ) : null}
        {criterion.criterion_type === "text" ? (
          <TextResponse criterion={criterion} onChange={onChange} value={value} />
        ) : null}
        {(criterion.criterion_type === "single_select" || criterion.criterion_type === "multi_select") &&
        (selectedRequiresComment || value.text_value) ? (
          <label className="mt-3 block text-sm text-slate-300">
            Supporting comment {selectedRequiresComment ? <span className="text-rose-300">(required)</span> : null}
            <textarea
              className="mt-2 min-h-24 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
              maxLength={criterion.configuration.max_length}
              onChange={(event) => onChange({ ...value, text_value: event.target.value })}
              value={value.text_value || ""}
            />
          </label>
        ) : null}
      </div>
      {error ? (
        <p className="mt-3 text-sm text-rose-300" id={errorId} role="alert">
          {error}
        </p>
      ) : null}
    </fieldset>
  );
}

function NumericField({
  criterion,
  onChange,
  value,
}: {
  criterion: CriterionSnapshot;
  onChange: (value: ResponseValue) => void;
  value: ResponseValue;
}) {
  const minimum = criterion.minimum_score ?? 1;
  const maximum = criterion.maximum_score ?? 5;
  const scores = Array.from({ length: maximum - minimum + 1 }, (_, index) => minimum + index);
  if (scores.length > 10) {
    return (
      <input
        aria-label={criterion.name}
        className="w-36 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
        max={maximum}
        min={minimum}
        onChange={(event) =>
          onChange({ ...emptyResponse(), numeric_value: event.target.value ? Number(event.target.value) : null })
        }
        type="number"
        value={value.numeric_value ?? ""}
      />
    );
  }
  return (
    <div aria-label={criterion.name} className="flex flex-wrap gap-2" role="group">
      {scores.map((score) => (
        <button
          aria-pressed={value.numeric_value === score}
          className={`min-w-11 rounded-lg border px-3 py-2 font-medium ${
            value.numeric_value === score
              ? "border-sky-400 bg-sky-500 text-slate-950"
              : "border-slate-700 hover:bg-slate-800"
          }`}
          key={score}
          onClick={() => onChange({ ...emptyResponse(), numeric_value: score })}
          type="button"
        >
          {score}
        </button>
      ))}
    </div>
  );
}

function TextResponse({
  criterion,
  onChange,
  value,
}: {
  criterion: CriterionSnapshot;
  onChange: (value: ResponseValue) => void;
  value: ResponseValue;
}) {
  const length = value.text_value?.length || 0;
  return (
    <label className="block">
      <span className="sr-only">{criterion.name}</span>
      <textarea
        aria-label={criterion.name}
        className="min-h-32 w-full rounded-lg border border-slate-700 bg-slate-950 p-3"
        maxLength={criterion.configuration.max_length}
        onChange={(event) => onChange({ ...emptyResponse(), text_value: event.target.value })}
        value={value.text_value || ""}
      />
      <span className="mt-1 block text-right text-xs text-slate-500">
        {length} / {criterion.configuration.max_length}
      </span>
    </label>
  );
}
