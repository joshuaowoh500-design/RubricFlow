type UserIdentity = {
  display_name?: string | null;
  username?: string | null;
  email?: string | null;
  annotator_display_name?: string | null;
  annotator_username?: string | null;
};

const labelOverrides: Record<string, string> = {
  admin: "Organization Admin",
  owner: "Owner",
  annotator: "Annotator",
  reviewer: "Reviewer",
  project_manager: "Project Manager",
  in_progress: "In progress",
  awaiting_review: "Awaiting review",
  returned_for_correction: "Returned for correction",
  no_eligible_reviewer: "No eligible Reviewer",
  not_started: "Not started",
  text_evaluation: "Text evaluation",
  image_evaluation: "Image evaluation",
  audio_evaluation: "Audio evaluation",
  video_evaluation: "Video evaluation",
  multimodal_evaluation: "Multimodal evaluation",
  translation_evaluation: "Translation evaluation",
  preference_evaluation: "Preference evaluation",
  search_quality: "Search quality",
  safety_evaluation: "Safety evaluation",
};

export function displayLabel(value: string | null | undefined, fallback = "Not available"): string {
  if (!value) return fallback;
  if (labelOverrides[value]) return labelOverrides[value];
  const words = value.replaceAll("_", " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : fallback;
}

export function roleLabel(value: string): string {
  return displayLabel(value, "Member");
}

export function userIdentity(
  user: UserIdentity,
  options: { includeEmail?: boolean; includeUsername?: boolean } = {},
): string {
  const username = user.username ?? user.annotator_username;
  const name = user.display_name?.trim() || user.annotator_display_name?.trim() || username?.trim() || user.email?.trim() || "Former user";
  if (options.includeEmail && user.email?.trim() && user.email.trim() !== name) {
    return `${name} — ${user.email.trim()}`;
  }
  if (options.includeUsername && username?.trim() && username.trim() !== name) {
    return `${name} · @${username.trim()}`;
  }
  return name;
}

export function formatDateTime(value: string | null | undefined, fallback = "Not recorded"): string {
  if (!value) return fallback;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return fallback;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function formatDate(value: string | null | undefined, fallback = "Not recorded"): string {
  if (!value) return fallback;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return fallback;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

export function taskLabel(externalId: string | null | undefined, taskType?: string | null): string {
  const identity = externalId?.trim() || "Task without external ID";
  return taskType ? `${identity} — ${displayLabel(taskType)}` : identity;
}
