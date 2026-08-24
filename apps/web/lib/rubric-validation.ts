import type {
  CriterionConfiguration,
  CriterionType,
  InstructionSnapshot,
  RejectionReasonSnapshot,
  Rubric,
  RubricCriterion,
} from "@rubricflow/types";

export type FieldErrors = Record<string, string>;

export type RubricEditorValue = {
  name: string;
  description: string;
  instructionTitle: string;
  formattedText: string;
  rejectionGuidance: string;
  playbackNotes: string;
  rejectionReasons: RejectionReasonSnapshot[];
};

export type CriterionEditorValue = {
  name: string;
  description: string;
  criterionType: CriterionType;
  isRequired: boolean;
  minimumScore: string;
  maximumScore: string;
  options: string[];
  helperText: string;
  renderAs: "" | "normal" | "dropdown" | "radio" | "buttons";
  commentRequiredOptions: string[];
  exclusiveOptions: string[];
  isFinalRationale: boolean;
  maxLength: string;
  maxSelected: string;
};

export type CriterionPayload = {
  name: string;
  description: string | null;
  criterion_type: CriterionType;
  is_required: boolean;
  minimum_score: number | null;
  maximum_score: number | null;
  allowed_options: string[] | null;
  configuration: CriterionConfiguration;
};

export function rubricEditorValue(rubric: Rubric): RubricEditorValue {
  return {
    name: rubric.name,
    description: rubric.description ?? "",
    instructionTitle: rubric.instructions.title ?? "",
    formattedText: rubric.instructions.formatted_text ?? "",
    rejectionGuidance: rubric.instructions.rejection_guidance ?? "",
    playbackNotes: rubric.instructions.playback_notes ?? "",
    rejectionReasons: rubric.instructions.rejection_reasons.map((reason) => ({ ...reason })),
  };
}

export function criterionEditorValue(
  criterion?: RubricCriterion,
  defaultOrder = 0,
): CriterionEditorValue & { displayOrder: number } {
  return {
    name: criterion?.name ?? "",
    description: criterion?.description ?? "",
    criterionType: criterion?.criterion_type ?? "numeric_score",
    isRequired: criterion?.is_required ?? true,
    minimumScore: criterion?.minimum_score?.toString() ?? "",
    maximumScore: criterion?.maximum_score?.toString() ?? "",
    options: [...(criterion?.allowed_options ?? [])],
    helperText: criterion?.configuration.helper_text ?? "",
    renderAs:
      (criterion?.configuration.render_as as CriterionEditorValue["renderAs"]) ?? "",
    commentRequiredOptions: [...(criterion?.configuration.comment_required_options ?? [])],
    exclusiveOptions: [...(criterion?.configuration.exclusive_options ?? [])],
    isFinalRationale: criterion?.configuration.is_final_rationale ?? false,
    maxLength: (criterion?.configuration.max_length ?? 10_000).toString(),
    maxSelected: criterion?.configuration.max_selected?.toString() ?? "",
    displayOrder: criterion?.display_order ?? defaultOrder,
  };
}

function optional(value: string): string | null {
  const cleaned = value.trim();
  return cleaned || null;
}

function validateOptionalLength(
  errors: FieldErrors,
  key: string,
  value: string,
  maximum: number,
  label: string,
) {
  if (value.length > maximum) errors[key] = `${label} must be ${maximum} characters or fewer.`;
}

export function validateRubric(value: RubricEditorValue): FieldErrors {
  const errors: FieldErrors = {};
  const name = value.name.trim();
  if (name.length < 2) errors.name = "Rubric name must contain at least 2 characters.";
  else if (name.length > 160) errors.name = "Rubric name must be 160 characters or fewer.";
  validateOptionalLength(errors, "description", value.description, 5_000, "Description");
  validateOptionalLength(
    errors,
    "instructionTitle",
    value.instructionTitle,
    200,
    "Instruction title",
  );
  validateOptionalLength(
    errors,
    "formattedText",
    value.formattedText,
    20_000,
    "Instructions",
  );
  validateOptionalLength(
    errors,
    "rejectionGuidance",
    value.rejectionGuidance,
    5_000,
    "Rejection guidance",
  );
  validateOptionalLength(
    errors,
    "playbackNotes",
    value.playbackNotes,
    5_000,
    "Playback guidance",
  );
  if (value.rejectionReasons.length > 50) {
    errors.rejectionReasons = "A rubric may define at most 50 rejection reasons.";
  }
  const seen = new Set<string>();
  value.rejectionReasons.forEach((reason, index) => {
    const reasonValue = reason.value.trim();
    const label = reason.label.trim();
    if (!reasonValue) {
      errors[`rejectionReasons.${index}.value`] = "Reason value is required.";
    } else if (reasonValue.length > 160) {
      errors[`rejectionReasons.${index}.value`] =
        "Reason value must be 160 characters or fewer.";
    } else if (seen.has(reasonValue)) {
      errors[`rejectionReasons.${index}.value`] = "Reason values must be unique.";
    }
    seen.add(reasonValue);
    if (!label) errors[`rejectionReasons.${index}.label`] = "Reason label is required.";
    else if (label.length > 160) {
      errors[`rejectionReasons.${index}.label`] =
        "Reason label must be 160 characters or fewer.";
    }
  });
  return errors;
}

export function rubricPayload(value: RubricEditorValue): {
  name: string;
  description: string | null;
  instructions: InstructionSnapshot;
} {
  return {
    name: value.name.trim(),
    description: optional(value.description),
    instructions: {
      title: optional(value.instructionTitle),
      formatted_text: optional(value.formattedText),
      rejection_guidance: optional(value.rejectionGuidance),
      playback_notes: optional(value.playbackNotes),
      rejection_reasons: value.rejectionReasons.map((reason) => ({
        value: reason.value.trim(),
        label: reason.label.trim(),
        comment_required: reason.comment_required,
      })),
    },
  };
}

function integerField(
  errors: FieldErrors,
  key: string,
  value: string,
  label: string,
): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  if (!Number.isInteger(parsed)) {
    errors[key] = `${label} must be a whole number.`;
    return null;
  }
  return parsed;
}

export function validateCriterion(value: CriterionEditorValue): FieldErrors {
  const errors: FieldErrors = {};
  const name = value.name.trim();
  if (!name) errors.name = "Criterion title is required.";
  else if (name.length > 160) errors.name = "Criterion title must be 160 characters or fewer.";
  validateOptionalLength(errors, "description", value.description, 5_000, "Description");
  validateOptionalLength(errors, "helperText", value.helperText, 2_000, "Helper text");

  const minimum = integerField(errors, "minimumScore", value.minimumScore, "Minimum score");
  const maximum = integerField(errors, "maximumScore", value.maximumScore, "Maximum score");
  if (minimum !== null && maximum !== null && minimum > maximum) {
    errors.maximumScore = "Maximum score must be greater than or equal to the minimum score.";
  }

  const maxLength = integerField(errors, "maxLength", value.maxLength, "Comment length");
  if (maxLength === null && !errors.maxLength) {
    errors.maxLength = "Maximum comment length is required.";
  } else if (maxLength !== null && (maxLength < 1 || maxLength > 50_000)) {
    errors.maxLength = "Maximum comment length must be between 1 and 50,000.";
  }

  const select =
    value.criterionType === "single_select" || value.criterionType === "multi_select";
  const cleanedOptions = value.options.map((option) => option.trim());
  if (select) {
    if (!cleanedOptions.length) errors.options = "Add at least one option.";
    const seen = new Set<string>();
    cleanedOptions.forEach((option, index) => {
      if (!option) errors[`options.${index}`] = "Option text is required.";
      else if (seen.has(option)) errors[`options.${index}`] = "Options must be unique.";
      seen.add(option);
    });
    if (value.options.length > 100) errors.options = "A criterion may define at most 100 options.";
  }

  if (value.criterionType !== "numeric_score" && (minimum !== null || maximum !== null)) {
    errors.minimumScore = "Score bounds are available only for numeric criteria.";
  }
  if (!select && value.options.length) {
    errors.options = "Options are available only for select criteria.";
  }
  if (value.criterionType !== "multi_select" && value.exclusiveOptions.length) {
    errors.exclusiveOptions = "Exclusive options require a multi-select criterion.";
  }
  if (value.exclusiveOptions.length > 20) {
    errors.exclusiveOptions = "At most 20 options may be exclusive.";
  }
  if (!select && value.commentRequiredOptions.length) {
    errors.commentRequiredOptions = "Supporting comments require a select criterion.";
  }
  if (value.commentRequiredOptions.length > 20) {
    errors.commentRequiredOptions =
      "At most 20 options may require supporting comments.";
  }
  if (value.isFinalRationale && value.criterionType !== "text") {
    errors.isFinalRationale = "Final rationale must use the text criterion type.";
  }
  if (
    value.criterionType === "rejection_reason" &&
    value.renderAs !== "" &&
    value.renderAs !== "normal"
  ) {
    errors.renderAs = "Rejection reasons may use only automatic or normal display.";
  }

  const maxSelected = integerField(errors, "maxSelected", value.maxSelected, "Maximum selections");
  if (value.criterionType !== "multi_select" && maxSelected !== null) {
    errors.maxSelected = "Maximum selections requires a multi-select criterion.";
  } else if (
    value.criterionType === "multi_select" &&
    maxSelected !== null &&
    (maxSelected < 1 || maxSelected > cleanedOptions.length)
  ) {
    errors.maxSelected = "Maximum selections must be between 1 and the option count.";
  }
  return errors;
}

export function criterionPayload(value: CriterionEditorValue): CriterionPayload {
  const select =
    value.criterionType === "single_select" || value.criterionType === "multi_select";
  const options = select ? value.options.map((option) => option.trim()) : null;
  const multi = value.criterionType === "multi_select";
  return {
    name: value.name.trim(),
    description: optional(value.description),
    criterion_type: value.criterionType,
    is_required: value.isRequired,
    minimum_score:
      value.criterionType === "numeric_score" && value.minimumScore.trim()
        ? Number(value.minimumScore)
        : null,
    maximum_score:
      value.criterionType === "numeric_score" && value.maximumScore.trim()
        ? Number(value.maximumScore)
        : null,
    allowed_options: options,
    configuration: {
      helper_text: optional(value.helperText),
      render_as:
        select || value.criterionType === "rejection_reason"
          ? value.renderAs || null
          : null,
      comment_required_options: select ? value.commentRequiredOptions : [],
      exclusive_options: multi ? value.exclusiveOptions : [],
      is_final_rationale: value.criterionType === "text" && value.isFinalRationale,
      max_length: Number(value.maxLength),
      max_selected: multi && value.maxSelected.trim() ? Number(value.maxSelected) : null,
    },
  };
}

export function validateRubricForPublish(
  rubric: RubricEditorValue,
  criteria: RubricCriterion[],
): FieldErrors {
  const errors = validateRubric(rubric);
  if (!criteria.length) errors.criteria = "Add at least one criterion before publishing.";
  let finalRationales = 0;
  criteria.forEach((criterion) => {
    const criterionErrors = validateCriterion(criterionEditorValue(criterion));
    Object.entries(criterionErrors).forEach(([key, message]) => {
      errors[`criterion.${criterion.id}.${key}`] = `${criterion.name}: ${message}`;
    });
    if (criterion.configuration.is_final_rationale) finalRationales += 1;
  });
  if (finalRationales > 1) {
    errors.finalRationale = "A rubric may contain at most one final rationale criterion.";
  }
  return errors;
}
