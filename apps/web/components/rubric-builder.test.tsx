import type { CriterionType, Rubric, RubricCriterion } from "@rubricflow/types";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "../lib/auth";
import {
  criterionEditorValue,
  criterionPayload,
  type CriterionEditorValue,
  validateCriterion,
} from "../lib/rubric-validation";
import { CriterionManager } from "./criterion-manager";
import { RubricBuilder } from "./rubric-builder";
import { RubricSummary } from "./rubric-summary";

vi.mock("../lib/auth", () => ({
  apiRequest: vi.fn(),
}));

const apiRequestMock = vi.mocked(apiRequest);

const configuration = {
  helper_text: null,
  render_as: null,
  comment_required_options: [] as string[],
  exclusive_options: [] as string[],
  is_final_rationale: false,
  max_length: 10_000,
  max_selected: null,
};

const rubric: Rubric = {
  id: "rubric-1",
  organization_id: "organization-1",
  project_id: "project-1",
  name: "Quality rubric",
  description: null,
  instructions: {
    title: null,
    formatted_text: null,
    rejection_guidance: null,
    playback_notes: null,
    rejection_reasons: [],
  },
  version: 1,
  status: "draft",
  created_by_id: "admin-1",
  created_at: "2026-07-25T00:00:00Z",
  updated_at: "2026-07-25T00:00:00Z",
};

function criterion(
  id: string,
  name: string,
  displayOrder: number,
  overrides: Partial<RubricCriterion> = {},
): RubricCriterion {
  return {
    id,
    rubric_id: rubric.id,
    name,
    description: null,
    display_order: displayOrder,
    criterion_type: "boolean",
    is_required: true,
    minimum_score: null,
    maximum_score: null,
    allowed_options: null,
    configuration: { ...configuration },
    ...overrides,
  };
}

describe("rubric builder validation", () => {
  it.each([
    [
      "numeric_score",
      {
        minimumScore: "1",
        maximumScore: "5",
      },
    ],
    [
      "single_select",
      {
        isRequired: false,
        options: ["Pass", "Fail"],
        commentRequiredOptions: ["Fail"],
        renderAs: "radio",
      },
    ],
    [
      "multi_select",
      {
        options: ["Timing", "Other", "No issue"],
        commentRequiredOptions: ["Other"],
        exclusiveOptions: ["No issue"],
        maxSelected: "2",
      },
    ],
    ["boolean", { isRequired: false }],
    ["text", { isFinalRationale: true, maxLength: "5000" }],
    ["rejection_reason", { isRequired: false, renderAs: "normal" }],
  ] satisfies [CriterionType, Record<string, unknown>][])(
    "accepts and serializes the %s criterion type",
    (criterionType, overrides) => {
      const value = {
        ...criterionEditorValue(),
        name: `${criterionType} field`,
        criterionType,
        ...overrides,
      } as CriterionEditorValue;
      expect(validateCriterion(value)).toEqual({});
      const payload = criterionPayload(value);
      expect(payload.criterion_type).toBe(criterionType);
      expect(payload.is_required).toBe(value.isRequired);
      if (criterionType === "multi_select") {
        expect(payload.configuration.exclusive_options).toEqual(["No issue"]);
        expect(payload.configuration.comment_required_options).toEqual(["Other"]);
      }
      if (criterionType === "text") {
        expect(payload.configuration.is_final_rationale).toBe(true);
      }
    },
  );

  it("reports numeric, option, exclusive, supporting-comment, and rationale errors", () => {
    expect(
      validateCriterion({
        ...criterionEditorValue(),
        name: "Score",
        minimumScore: "5",
        maximumScore: "1",
      }).maximumScore,
    ).toContain("greater than");

    const duplicateOptions = validateCriterion({
      ...criterionEditorValue(),
      name: "Labels",
      criterionType: "multi_select",
      options: ["Issue", "Issue", ""],
      exclusiveOptions: ["Issue"],
      commentRequiredOptions: ["Issue"],
    });
    expect(duplicateOptions["options.1"]).toContain("unique");
    expect(duplicateOptions["options.2"]).toContain("required");

    expect(
      validateCriterion({
        ...criterionEditorValue(),
        name: "Invalid exclusive",
        criterionType: "single_select",
        options: ["Pass"],
        exclusiveOptions: ["Pass"],
      }).exclusiveOptions,
    ).toContain("multi-select");
    expect(
      validateCriterion({
        ...criterionEditorValue(),
        name: "Invalid rationale",
        criterionType: "boolean",
        isFinalRationale: true,
      }).isFinalRationale,
    ).toContain("text");
  });
});

describe("criterion manager workflow", () => {
  beforeEach(() => {
    apiRequestMock.mockReset();
  });

  it("creates a multi-select criterion with comments and an exclusive option", async () => {
    apiRequestMock.mockImplementation(async (_path, init) => {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      return {
        id: "criterion-created",
        rubric_id: rubric.id,
        display_order: 0,
        ...body,
      } as never;
    });
    render(
      <CriterionManager
        initialCriteria={[]}
        projectId={rubric.project_id}
        rubricId={rubric.id}
      />,
    );

    fireEvent.change(screen.getByLabelText("Criterion title"), {
      target: { value: "Observed issues" },
    });
    fireEvent.change(screen.getByLabelText("Criterion type"), {
      target: { value: "multi_select" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add option" }));
    fireEvent.click(screen.getByRole("button", { name: "Add option" }));
    const optionInputs = [
      screen.getByLabelText("Option 1"),
      screen.getByLabelText("Option 2"),
    ];
    fireEvent.change(optionInputs[0], { target: { value: "Other" } });
    fireEvent.change(optionInputs[1], { target: { value: "No issue" } });

    const optionCards = screen.getAllByText(/Option [12]/).map((label) =>
      label.closest("div.rounded-lg"),
    );
    fireEvent.click(
      within(optionCards[0] as HTMLElement).getByLabelText(
        "Supporting comment required",
      ),
    );
    fireEvent.click(
      within(optionCards[1] as HTMLElement).getByLabelText("Exclusive option"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Add criterion" }));

    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(1));
    const payload = JSON.parse(
      String(apiRequestMock.mock.calls[0][1]?.body),
    ) as {
      configuration: {
        comment_required_options: string[];
        exclusive_options: string[];
      };
    };
    expect(payload.configuration.comment_required_options).toEqual(["Other"]);
    expect(payload.configuration.exclusive_options).toEqual(["No issue"]);
    expect(await screen.findByText("Observed issues")).toBeInTheDocument();
  });

  it("edits, reorders, and deletes criteria", async () => {
    const first = criterion("criterion-1", "Accuracy", 0);
    const second = criterion("criterion-2", "Rationale", 1, {
      criterion_type: "text",
    });
    apiRequestMock
      .mockResolvedValueOnce({ ...first, name: "Edited accuracy" })
      .mockResolvedValueOnce([
        { ...second, display_order: 0 },
        { ...first, name: "Edited accuracy", display_order: 1 },
      ])
      .mockResolvedValueOnce(undefined);
    render(
      <CriterionManager
        initialCriteria={[first, second]}
        projectId={rubric.project_id}
        rubricId={rubric.id}
      />,
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    fireEvent.change(screen.getByLabelText("Criterion title"), {
      target: { value: "Edited accuracy" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save criterion" }));
    expect(await screen.findByText("Edited accuracy")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Move Rationale up" }));
    await waitFor(() =>
      expect(apiRequestMock.mock.calls[1][0]).toContain("/criteria/reorder"),
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(3));
  });

  it("shows field-level validation and API errors without creating invalid criteria", async () => {
    apiRequestMock.mockRejectedValue(new Error("Criterion order already exists"));
    render(
      <CriterionManager
        initialCriteria={[]}
        projectId={rubric.project_id}
        rubricId={rubric.id}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Add criterion" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Criterion title is required",
    );
    expect(apiRequestMock).not.toHaveBeenCalled();

    fireEvent.change(screen.getByRole("textbox", { name: /Criterion title/ }), {
      target: { value: "Valid title" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add criterion" }));
    expect(await screen.findByText("Criterion order already exists")).toBeInTheDocument();
  });

  it("prevents a second final rationale before saving", () => {
    render(
      <CriterionManager
        initialCriteria={[
          criterion("criterion-1", "Existing rationale", 0, {
            criterion_type: "text",
            configuration: { ...configuration, is_final_rationale: true },
          }),
        ]}
        projectId={rubric.project_id}
        rubricId={rubric.id}
      />,
    );
    fireEvent.change(screen.getByLabelText("Criterion title"), {
      target: { value: "Second rationale" },
    });
    fireEvent.change(screen.getByLabelText("Criterion type"), {
      target: { value: "text" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: /Final rationale/ }));
    fireEvent.click(screen.getByRole("button", { name: "Add criterion" }));
    expect(screen.getByText(/already has a final rationale/)).toBeInTheDocument();
    expect(apiRequestMock).not.toHaveBeenCalled();
  });
});

describe("rubric-level builder workflow", () => {
  beforeEach(() => {
    apiRequestMock.mockReset();
  });

  it("saves instructions, playback guidance, and rejection reasons", async () => {
    apiRequestMock.mockImplementation(async (_path, init) => ({
      ...rubric,
      ...(JSON.parse(String(init?.body)) as Partial<Rubric>),
    }));
    render(
      <RubricBuilder
        initialCriteria={[]}
        onCreateVersion={vi.fn()}
        onPublish={vi.fn()}
        onRubricChanged={vi.fn()}
        projectId={rubric.project_id}
        rubric={rubric}
      />,
    );
    fireEvent.change(screen.getByLabelText("Playback guidance"), {
      target: { value: "Play once at normal speed." },
    });
    fireEvent.change(screen.getByLabelText("Rejection guidance"), {
      target: { value: "Reject only unusable tasks." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add rejection reason" }));
    fireEvent.change(screen.getByLabelText("Reason value"), {
      target: { value: "missing_media" },
    });
    fireEvent.change(screen.getByLabelText("Display label"), {
      target: { value: "Media is missing" },
    });
    fireEvent.click(screen.getByLabelText("Additional comment required"));
    fireEvent.click(screen.getByRole("button", { name: "Save rubric settings" }));

    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(1));
    const payload = JSON.parse(String(apiRequestMock.mock.calls[0][1]?.body)) as {
      instructions: Rubric["instructions"];
    };
    expect(payload.instructions.playback_notes).toBe("Play once at normal speed.");
    expect(payload.instructions.rejection_reasons).toEqual([
      {
        value: "missing_media",
        label: "Media is missing",
        comment_required: true,
      },
    ]);
  });

  it("validates before publish and blocks unsaved changes", () => {
    const onPublish = vi.fn();
    const { rerender } = render(
      <RubricBuilder
        initialCriteria={[]}
        onCreateVersion={vi.fn()}
        onPublish={onPublish}
        onRubricChanged={vi.fn()}
        projectId={rubric.project_id}
        rubric={rubric}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Publish draft" }));
    expect(screen.getByText("Add at least one criterion before publishing.")).toBeInTheDocument();
    expect(onPublish).not.toHaveBeenCalled();

    rerender(
      <RubricBuilder
        initialCriteria={[criterion("criterion-1", "Decision", 0)]}
        onCreateVersion={vi.fn()}
        onPublish={onPublish}
        onRubricChanged={vi.fn()}
        projectId={rubric.project_id}
        rubric={rubric}
      />,
    );
    fireEvent.change(screen.getByLabelText("Rubric name"), {
      target: { value: "Unsaved name" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Publish draft" }));
    expect(screen.getByText(/Save or cancel all rubric/)).toBeInTheDocument();
    expect(onPublish).not.toHaveBeenCalled();
  });

  it("surfaces save failures", async () => {
    apiRequestMock.mockRejectedValue(new Error("Unable to update rubric"));
    render(
      <RubricBuilder
        initialCriteria={[]}
        onCreateVersion={vi.fn()}
        onPublish={vi.fn()}
        onRubricChanged={vi.fn()}
        projectId={rubric.project_id}
        rubric={rubric}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Save rubric settings" }));
    expect(await screen.findByText("Unable to update rubric")).toBeInTheDocument();
  });

  it("renders published rubric settings without edit controls", () => {
    render(
      <RubricSummary
        criteria={[
          criterion("criterion-1", "Observed issues", 0, {
            criterion_type: "multi_select",
            allowed_options: ["Other", "No issue"],
            configuration: {
              ...configuration,
              comment_required_options: ["Other"],
              exclusive_options: ["No issue"],
            },
          }),
        ]}
        rubric={{
          ...rubric,
          status: "published",
          instructions: {
            ...rubric.instructions,
            playback_notes: "Play once.",
            rejection_reasons: [
              {
                value: "missing",
                label: "Media missing",
                comment_required: true,
              },
            ],
          },
        }}
      />,
    );
    expect(screen.getByText("Read-only rubric definition")).toBeInTheDocument();
    expect(screen.getByText("Play once.")).toBeInTheDocument();
    expect(screen.getByText(/No issue · exclusive/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save rubric settings" })).not.toBeInTheDocument();
  });
});
