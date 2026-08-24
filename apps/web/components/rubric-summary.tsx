import type { Rubric, RubricCriterion } from "@rubricflow/types";

import { displayLabel } from "../lib/display";

export function RubricSummary({
  rubric,
  criteria,
}: {
  rubric: Rubric;
  criteria: RubricCriterion[];
}) {
  return (
    <section className="space-y-5 rounded-xl border border-slate-800 p-5">
      <div>
        <h3 className="text-lg font-semibold">Read-only rubric definition</h3>
        <p className="mt-1 text-sm text-slate-400">
          Published and archived versions are immutable. Create a new version to edit.
        </p>
      </div>
      {rubric.description ? <p className="text-sm text-slate-300">{rubric.description}</p> : null}
      <dl className="grid gap-4 text-sm md:grid-cols-2">
        {rubric.instructions.title ? (
          <div>
            <dt className="font-medium text-slate-200">Instruction heading</dt>
            <dd className="mt-1 text-slate-400">{rubric.instructions.title}</dd>
          </div>
        ) : null}
        {rubric.instructions.formatted_text ? (
          <div>
            <dt className="font-medium text-slate-200">Evaluation instructions</dt>
            <dd className="mt-1 whitespace-pre-wrap text-slate-400">
              {rubric.instructions.formatted_text}
            </dd>
          </div>
        ) : null}
        {rubric.instructions.playback_notes ? (
          <div>
            <dt className="font-medium text-slate-200">Playback guidance</dt>
            <dd className="mt-1 whitespace-pre-wrap text-slate-400">
              {rubric.instructions.playback_notes}
            </dd>
          </div>
        ) : null}
        {rubric.instructions.rejection_guidance ? (
          <div>
            <dt className="font-medium text-slate-200">Rejection guidance</dt>
            <dd className="mt-1 whitespace-pre-wrap text-slate-400">
              {rubric.instructions.rejection_guidance}
            </dd>
          </div>
        ) : null}
      </dl>
      {rubric.instructions.rejection_reasons.length ? (
        <div>
          <h4 className="font-medium">Rejection reasons</h4>
          <ul className="mt-2 space-y-2 text-sm text-slate-300">
            {rubric.instructions.rejection_reasons.map((reason) => (
              <li className="rounded-lg bg-slate-950/50 p-3" key={reason.value}>
                {reason.label}
                {reason.comment_required ? (
                  <span className="ml-2 text-xs text-amber-300">Comment required</span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div>
        <h4 className="font-medium">Criteria</h4>
        <ol className="mt-3 space-y-3">
          {criteria.map((criterion, index) => (
            <li className="rounded-lg border border-slate-800 p-4" key={criterion.id}>
              <p className="font-semibold">
                <span className="mr-2 text-slate-500">{index + 1}.</span>
                {criterion.name}
              </p>
              <p className="mt-1 text-sm text-slate-400">
                {displayLabel(criterion.criterion_type)} ·{" "}
                {criterion.is_required ? "Required" : "Optional"}
              </p>
              {criterion.description ? (
                <p className="mt-2 text-sm text-slate-300">{criterion.description}</p>
              ) : null}
              {criterion.configuration.helper_text ? (
                <p className="mt-1 text-xs text-slate-400">
                  {criterion.configuration.helper_text}
                </p>
              ) : null}
              {criterion.minimum_score !== null || criterion.maximum_score !== null ? (
                <p className="mt-2 text-sm text-slate-400">
                  Range: {criterion.minimum_score ?? "unbounded"}–{criterion.maximum_score ?? "unbounded"}
                </p>
              ) : null}
              {criterion.allowed_options?.length ? (
                <ul className="mt-2 flex flex-wrap gap-2 text-xs">
                  {criterion.allowed_options.map((option) => (
                    <li className="rounded-full bg-slate-800 px-2 py-1" key={option}>
                      {option}
                      {criterion.configuration.exclusive_options.includes(option)
                        ? " · exclusive"
                        : ""}
                      {criterion.configuration.comment_required_options.includes(option)
                        ? " · comment required"
                        : ""}
                    </li>
                  ))}
                </ul>
              ) : null}
              {criterion.configuration.is_final_rationale ? (
                <p className="mt-2 text-xs font-semibold text-sky-300">Final rationale</p>
              ) : null}
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
