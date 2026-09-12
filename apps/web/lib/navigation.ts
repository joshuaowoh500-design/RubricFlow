export const PROJECT_SECTIONS = [
  { key: "overview", label: "Overview" },
  { key: "members", label: "Members" },
  { key: "rubrics", label: "Rubrics" },
  { key: "task-batches", label: "Task batches" },
  { key: "tasks", label: "Tasks" },
  { key: "assignments", label: "Assignments" },
  { key: "evaluations", label: "Evaluations" },
  { key: "review-recovery", label: "Review recovery" },
  { key: "exports", label: "Exports" },
] as const;

export type ProjectSection = (typeof PROJECT_SECTIONS)[number]["key"];

export function projectSectionFromQuery(value: string | null): ProjectSection {
  return PROJECT_SECTIONS.some((item) => item.key === value) ? value as ProjectSection : "overview";
}

export function projectSectionHref(
  pathname: string,
  currentQuery: string,
  nextSection: ProjectSection,
  focus?: string,
): string {
  const query = new URLSearchParams(currentQuery);
  if (nextSection === "overview") query.delete("section");
  else query.set("section", nextSection);
  if (focus) query.set("focus", focus);
  else query.delete("focus");
  const suffix = query.toString();
  return suffix ? `${pathname}?${suffix}` : pathname;
}
