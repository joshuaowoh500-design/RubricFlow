import type {
  MediaItem,
  MediaLayout,
  ProjectType,
  Task,
  TaskType,
} from "@rubricflow/types";

export type MetadataField = { key: string; value: string };
export type TaskDraft = {
  externalId: string;
  priority: string;
  batchId: string;
  sourceName: string;
  sourceReference: string;
  sourceLanguage: string;
  items: MediaItem[];
  metadata: MetadataField[];
};

export type TaskDraftErrors = Record<string, string>;

export const projectTaskType: Record<ProjectType, TaskType> = {
  text_evaluation: "text",
  image_evaluation: "image",
  audio_evaluation: "audio",
  video_evaluation: "video",
  multimodal_evaluation: "multimodal",
  translation_evaluation: "translation",
  search_quality: "text",
  safety_evaluation: "text",
  preference_evaluation: "preference_comparison",
};

function item(
  id: string,
  label: string,
  mediaType: MediaItem["media_type"],
  role: string,
): MediaItem {
  return {
    id,
    label,
    media_type: mediaType,
    url: null,
    text: mediaType === "text" ? "" : null,
    language: null,
    role,
    alt_text: null,
    copy_allowed: false,
  };
}

export function newTaskDraft(taskType: TaskType): TaskDraft {
  let items: MediaItem[];
  if (taskType === "translation") {
    items = [
      item("source", "Source text", "text", "source"),
      item("translation", "Translation", "text", "translation"),
    ];
  } else if (taskType === "preference_comparison") {
    items = [
      item("candidate_a", "Candidate A", "text", "candidate_a"),
      item("candidate_b", "Candidate B", "text", "candidate_b"),
    ];
  } else if (taskType === "multimodal") {
    items = [
      item("text", "Text", "text", "source"),
      item("media", "Media", "image", "context"),
    ];
  } else {
    items = [item("primary", "Primary content", taskType, "source")];
  }
  return {
    externalId: "",
    priority: "0",
    batchId: "",
    sourceName: "",
    sourceReference: "",
    sourceLanguage: "",
    items,
    metadata: [],
  };
}

function isHttpsUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return parsed.protocol === "https:" && Boolean(parsed.hostname) && !parsed.username && !parsed.password;
  } catch {
    return false;
  }
}

export function validateTaskDraft(draft: TaskDraft, taskType: TaskType): TaskDraftErrors {
  const errors: TaskDraftErrors = {};
  if (!draft.externalId.trim()) errors.externalId = "External ID is required.";
  if (draft.externalId.trim().length > 160) errors.externalId = "External ID must be 160 characters or fewer.";
  const priority = Number(draft.priority);
  if (!Number.isInteger(priority) || priority < 0) errors.priority = "Priority must be a non-negative whole number.";
  const ids = draft.items.map((entry) => entry.id.trim());
  if (ids.some((id) => !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(id))) {
    errors.items = "Media IDs may contain letters, numbers, underscores, and hyphens.";
  } else if (new Set(ids).size !== ids.length) {
    errors.items = "Media IDs must be unique.";
  }
  draft.items.forEach((entry, index) => {
    if (!entry.label.trim()) errors[`item.${index}.label`] = "Label is required.";
    if (entry.media_type === "text") {
      if (!entry.text?.trim()) errors[`item.${index}.content`] = "Text content is required.";
    } else if (!entry.url?.trim() || !isHttpsUrl(entry.url)) {
      errors[`item.${index}.content`] = "A browser-loadable HTTPS URL is required.";
    }
  });
  if (taskType === "multimodal") {
    if (draft.items.length < 2 || new Set(draft.items.map((entry) => entry.media_type)).size < 2) {
      errors.items = "Multimodal tasks require at least two different media types.";
    }
  }
  if (taskType === "translation") {
    if (draft.items.some((entry) => !entry.language?.trim())) {
      errors.items = "Source and translation languages are required.";
    }
  }
  const metadataKeys = draft.metadata.map((entry) => entry.key.trim()).filter(Boolean);
  if (draft.metadata.some((entry) => !entry.key.trim() || !entry.value.trim())) {
    errors.metadata = "Each metadata row requires both a key and value.";
  } else if (new Set(metadataKeys).size !== metadataKeys.length) {
    errors.metadata = "Metadata keys must be unique.";
  }
  return errors;
}

export function taskPayload(draft: TaskDraft, taskType: TaskType) {
  const layout: MediaLayout =
    taskType === "preference_comparison"
      ? "preference_pair"
      : taskType === "translation"
        ? "side_by_side"
        : taskType === "multimodal"
          ? "stacked"
          : "single";
  return {
    batch_id: draft.batchId || null,
    external_id: draft.externalId.trim(),
    task_type: taskType,
    priority: Number(draft.priority),
    source_payload: {
      source: {
        source_name: draft.sourceName.trim() || null,
        source_reference: draft.sourceReference.trim() || null,
        language: draft.sourceLanguage.trim() || null,
      },
      media: {
        layout,
        items: draft.items.map((entry) => ({
          ...entry,
          id: entry.id.trim(),
          label: entry.label.trim(),
          url: entry.media_type === "text" ? null : entry.url?.trim() || null,
          text: entry.media_type === "text" ? entry.text?.trim() || null : null,
          language: entry.language?.trim() || null,
          role: entry.role?.trim() || null,
          alt_text: entry.alt_text?.trim() || null,
        })),
      },
    },
    metadata: Object.fromEntries(draft.metadata.map((entry) => [entry.key.trim(), entry.value.trim()])),
  };
}

export function draftFromTask(task: Task): TaskDraft {
  const payload = task.source_payload as {
    source?: { source_name?: string; source_reference?: string; language?: string };
    media?: { items?: MediaItem[] };
  };
  return {
    externalId: task.external_id,
    priority: String(task.priority),
    batchId: task.batch_id ?? "",
    sourceName: payload.source?.source_name ?? "",
    sourceReference: payload.source?.source_reference ?? "",
    sourceLanguage: payload.source?.language ?? "",
    items: payload.media?.items ?? newTaskDraft(task.task_type).items,
    metadata: Object.entries(task.metadata).map(([key, value]) => ({ key, value: String(value) })),
  };
}
