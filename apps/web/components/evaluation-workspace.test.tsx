import type {
  AdminEvaluationDetail,
  CriterionSnapshot,
  Evaluation,
  EvaluationResponse,
  ResponseValue,
} from "@rubricflow/types";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DynamicRubricForm, emptyResponse } from "./dynamic-rubric-form";
import { EvaluationWorkspace, ReadOnlyEvaluationDetail } from "./evaluation-workspace";
import { InstructionPanel } from "./instruction-panel";
import { MediaViewer } from "./media-viewer";
import { TaskNavigation } from "./task-navigation";

const baseConfiguration = {
  helper_text: null,
  render_as: null,
  comment_required_options: [] as string[],
  exclusive_options: [] as string[],
  is_final_rationale: false,
  max_length: 1000,
  max_selected: null,
};

const criteria: CriterionSnapshot[] = [
  {
    id: "numeric",
    name: "Accuracy",
    description: "Rate the candidate.",
    display_order: 0,
    criterion_type: "numeric_score",
    is_required: true,
    minimum_score: 1,
    maximum_score: 5,
    allowed_options: null,
    configuration: { ...baseConfiguration, helper_text: "1 is poor; 5 is excellent." },
  },
  {
    id: "single",
    name: "Comfort sharing",
    description: null,
    display_order: 1,
    criterion_type: "single_select",
    is_required: true,
    minimum_score: null,
    maximum_score: null,
    allowed_options: ["Comfortable", "Unsure"],
    configuration: { ...baseConfiguration },
  },
  {
    id: "multi",
    name: "Visual issues",
    description: null,
    display_order: 2,
    criterion_type: "multi_select",
    is_required: true,
    minimum_score: null,
    maximum_score: null,
    allowed_options: ["Other issue", "Blurriness", "No issue found"],
    configuration: {
      ...baseConfiguration,
      comment_required_options: ["Other issue"],
      exclusive_options: ["No issue found"],
    },
  },
  {
    id: "boolean",
    name: "Candidate acceptable",
    description: null,
    display_order: 3,
    criterion_type: "boolean",
    is_required: false,
    minimum_score: null,
    maximum_score: null,
    allowed_options: null,
    configuration: { ...baseConfiguration },
  },
  {
    id: "text",
    name: "Final rationale",
    description: null,
    display_order: 4,
    criterion_type: "text",
    is_required: true,
    minimum_score: null,
    maximum_score: null,
    allowed_options: null,
    configuration: { ...baseConfiguration, is_final_rationale: true },
  },
];

function response(
  criterion: CriterionSnapshot,
  value: Partial<ResponseValue>,
): EvaluationResponse {
  return {
    id: `response-${criterion.id}`,
    criterion_id: criterion.id,
    criterion_snapshot: criterion,
    response_type: criterion.criterion_type,
    ...emptyResponse(),
    ...value,
    created_at: "2026-07-22T00:00:00Z",
    updated_at: "2026-07-22T00:00:00Z",
  };
}

function evaluation(overrides: Partial<Evaluation> = {}): Evaluation {
  return {
    id: "evaluation-1",
    organization_id: "organization-1",
    project_id: "project-1",
    task_id: "task-1",
    assignment_id: "assignment-1",
    annotator_id: "annotator-1",
    rubric_id: "rubric-1",
    rubric_version: 2,
    snapshot_schema_version: 1,
    status: "in_progress",
    version: 0,
    started_at: "2026-07-22T00:00:00Z",
    last_saved_at: null,
    submitted_at: null,
    rejected_at: null,
    created_at: "2026-07-22T00:00:00Z",
    updated_at: "2026-07-22T00:00:00Z",
    task: {
      id: "task-1",
      external_id: "sample-101",
      task_type: "multimodal",
      batch_id: null,
      source_payload: {},
      metadata: {},
    },
    media: {
      layout: "side_by_side",
      items: [
        {
          id: "source",
          label: "Source",
          media_type: "text",
          url: null,
          text: "Original content",
          language: "ja",
          role: "source",
          alt_text: null,
          copy_allowed: true,
        },
        {
          id: "candidate",
          label: "Candidate",
          media_type: "text",
          url: null,
          text: "Candidate content",
          language: "en",
          role: "candidate",
          alt_text: null,
          copy_allowed: false,
        },
      ],
    },
    rubric: {
      id: "rubric-1",
      name: "Universal quality",
      description: null,
      version: 2,
      instructions: {
        title: "Evaluation instructions",
        formatted_text: "Compare both items carefully.",
        rejection_guidance: "Reject tasks with missing media.",
        playback_notes: null,
        rejection_reasons: [
          {
            value: "missing_media",
            label: "Required media is missing",
            comment_required: true,
          },
        ],
      },
      criteria,
    },
    responses: [],
    rejection: null,
    ...overrides,
  };
}

function completeEvaluation(overrides: Partial<Evaluation> = {}): Evaluation {
  return evaluation({
    responses: [
      response(criteria[0], { numeric_value: 4 }),
      response(criteria[1], { selected_options: ["Comfortable"] }),
      response(criteria[2], { selected_options: ["No issue found"] }),
      response(criteria[3], { boolean_value: true }),
      response(criteria[4], { text_value: "The candidate is accurate and comfortable." }),
    ],
    ...overrides,
  });
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Phase Four evaluation workspace", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("uses a desktop split screen that stacks without horizontal scrolling on narrow screens", () => {
    render(<EvaluationWorkspace initialEvaluation={evaluation()} navigation={null} />);
    expect(screen.getByTestId("evaluation-layout")).toHaveClass("grid-cols-1", "lg:grid-cols-2");
    expect(screen.getByLabelText("Task media")).toBeInTheDocument();
    expect(screen.getByText("Original content")).toBeInTheDocument();
    expect(screen.getByText("Candidate content")).toBeInTheDocument();
  });

  it("renders validated HTTPS image, audio, and video URLs as browser sources", () => {
    render(
      <MediaViewer
        media={{
          layout: "stacked",
          items: [
            {
              id: "image",
              label: "Candidate frame",
              media_type: "image",
              url: "https://media.example.test/frame.png",
              text: null,
              language: null,
              role: "candidate",
              alt_text: "Candidate frame preview",
              copy_allowed: false,
            },
            {
              id: "audio",
              label: "Candidate audio",
              media_type: "audio",
              url: "https://media.example.test/audio.mp3",
              text: null,
              language: "en",
              role: "candidate",
              alt_text: null,
              copy_allowed: false,
            },
            {
              id: "video",
              label: "Candidate video",
              media_type: "video",
              url: "https://media.example.test/video.mp4",
              text: null,
              language: "en",
              role: "candidate",
              alt_text: null,
              copy_allowed: false,
            },
          ],
        }}
      />,
    );
    expect(screen.getByRole("img", { name: "Candidate frame preview" })).toHaveAttribute(
      "src",
      "https://media.example.test/frame.png",
    );
    expect(screen.getByLabelText("Candidate audio")).toHaveAttribute(
      "src",
      "https://media.example.test/audio.mp3",
    );
    expect(screen.getByLabelText("Candidate video")).toHaveAttribute(
      "src",
      "https://media.example.test/video.mp4",
    );
  });

  it("renders numeric, single-select, multi-select, boolean, and text criteria dynamically", () => {
    render(<DynamicRubricForm criteria={criteria} onChange={vi.fn()} values={{}} />);
    expect(screen.getByRole("group", { name: "Accuracy" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Comfortable" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Other issue" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yes" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Final rationale" })).toBeInTheDocument();
  });

  it("supports one-click and keyboard numeric ratings", () => {
    function Harness() {
      const [value, setValue] = React.useState<Record<string, ResponseValue>>({});
      return <DynamicRubricForm criteria={[criteria[0]]} onChange={(id, next) => setValue({ [id]: next })} values={value} />;
    }
    render(<Harness />);
    const scoreThree = screen.getByRole("button", { name: "3" });
    fireEvent.click(scoreThree);
    expect(scoreThree).toHaveAttribute("aria-pressed", "true");
    fireEvent.keyDown(scoreThree, { key: "5" });
    expect(screen.getByRole("button", { name: "5" })).toHaveAttribute("aria-pressed", "true");
  });

  it("requires configured fields and a final rationale before submission", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<EvaluationWorkspace initialEvaluation={evaluation()} navigation={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Submit evaluation" }));
    expect(await screen.findByText("4 fields need attention.")).toBeInTheDocument();
    expect(screen.getByText("Add a final rationale.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the Other comment and makes No issue found mutually exclusive", () => {
    function Harness() {
      const [value, setValue] = React.useState<Record<string, ResponseValue>>({});
      return <DynamicRubricForm criteria={[criteria[2]]} onChange={(id, next) => setValue({ [id]: next })} values={value} />;
    }
    render(<Harness />);
    const other = screen.getByRole("checkbox", { name: "Other issue" });
    fireEvent.click(other);
    expect(screen.getByText(/Supporting comment/)).toBeInTheDocument();
    const noIssue = screen.getByRole("checkbox", { name: "No issue found" });
    fireEvent.click(noIssue);
    expect(noIssue).toBeChecked();
    expect(other).not.toBeChecked();
  });

  it("shows autosave progress and a successful Saved state", async () => {
    const saved = evaluation({
      version: 1,
      last_saved_at: "2026-07-22T00:01:00Z",
      responses: [response(criteria[0], { numeric_value: 5 })],
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(saved)));
    render(<EvaluationWorkspace initialEvaluation={evaluation()} navigation={null} />);
    fireEvent.click(screen.getByRole("button", { name: "5" }));
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Saving…")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Saved")).toBeInTheDocument());
  });

  it("preserves local answers and reports an optimistic-concurrency conflict", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ detail: "Evaluation version conflict" }, 409)),
    );
    render(<EvaluationWorkspace initialEvaluation={evaluation()} navigation={null} />);
    const score = screen.getByRole("button", { name: "4" });
    fireEvent.click(score);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByText("Save conflict")).toBeInTheDocument());
    expect(score).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/unsaved answers are preserved/i)).toBeInTheDocument();
  });

  it("opens a guarded rejection modal and locks after confirmed rejection", async () => {
    const rejected = evaluation({
      status: "rejected",
      version: 1,
      rejected_at: "2026-07-22T00:02:00Z",
      rejection: {
        rejection_reason: "missing_media",
        additional_comment: "Candidate is unavailable.",
        created_at: "2026-07-22T00:02:00Z",
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(rejected)));
    render(<EvaluationWorkspace initialEvaluation={evaluation()} navigation={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(screen.getByRole("dialog", { name: "Reject this task?" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: /Required media is missing/ }));
    fireEvent.change(screen.getByLabelText("Additional comment"), {
      target: { value: "Candidate is unavailable." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm rejection" }));
    await waitFor(() => expect(screen.getByText(/is rejected and read-only/i)).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Submit evaluation" })).not.toBeInTheDocument();
  });

  it("locks a successful submission and exposes keyboard shortcut help", async () => {
    const submitted = completeEvaluation({
      status: "submitted",
      version: 1,
      submitted_at: "2026-07-22T00:03:00Z",
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(submitted)));
    render(<EvaluationWorkspace initialEvaluation={completeEvaluation()} navigation={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Shortcuts" }));
    expect(screen.getByRole("dialog", { name: "Keyboard shortcuts" })).toHaveTextContent("Ctrl/⌘ + Enter");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.keyDown(window, { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(screen.getByText(/is submitted and read-only/i)).toBeInTheDocument());
    expect(screen.getByRole("textbox", { name: "Final rationale" })).toBeDisabled();
  });

  it("collapses instructions and remembers the non-sensitive preference locally", () => {
    render(<InstructionPanel instructions={evaluation().rubric.instructions} rubricId="rubric-1" />);
    expect(screen.getByText("Compare both items carefully.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Collapse" }));
    expect(screen.queryByText("Compare both items carefully.")).not.toBeInTheDocument();
    expect(window.localStorage.getItem("rubricflow:instructions-collapsed:rubric-1")).toBe("true");
  });

  it("renders queue position with previous and next navigation controls", () => {
    render(
      <TaskNavigation
        dirty={false}
        navigation={{
          previous_assignment_id: "assignment-1",
          next_assignment_id: "assignment-3",
          current_position: 2,
          total_assignments: 10,
        }}
      />,
    );
    const navigation = screen.getByRole("navigation", { name: "Task queue navigation" });
    expect(within(navigation).getByText("Task 2 of 10")).toBeInTheDocument();
    expect(within(navigation).getByRole("button", { name: "Previous" })).toBeEnabled();
    expect(within(navigation).getByRole("button", { name: "Next" })).toBeEnabled();
  });

  it("renders the admin evaluation detail as read-only with audit history", () => {
    const detail: AdminEvaluationDetail = {
      ...completeEvaluation({ status: "submitted", submitted_at: "2026-07-22T00:03:00Z" }),
      project_name: "Universal Evaluation",
      batch_name: null,
      annotator_display_name: "Ada Annotator",
      annotator_username: "ada",
      audit_events: [
        {
          event_type: "evaluation_submitted",
          created_at: "2026-07-22T00:03:00Z",
          user_id: "annotator-1",
          actor_display_name: "Ada Annotator",
        },
      ],
    };
    render(<ReadOnlyEvaluationDetail evaluation={detail} />);
    expect(screen.getByTestId("admin-evaluation-detail")).toBeInTheDocument();
    expect(screen.getByText(/Ada Annotator · Evaluation submitted ·/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Final rationale" })).toBeDisabled();
  });
});
