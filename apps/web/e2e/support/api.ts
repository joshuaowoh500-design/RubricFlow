import { expect, type APIRequestContext } from "@playwright/test";

export const accounts = {
  owner: { email: "e2e-owner@example.test", password: "E2EOwnerPassword1!" },
  annotator: { email: "e2e-annotator@example.test", password: "E2EWorkerPassword1!" },
  reviewer: { email: "e2e-reviewer@example.test", password: "E2EWorkerPassword1!" },
} as const;

export type Seed = {
  organizationId: string;
  projectId: string;
  ingestionProjectId: string;
  assignmentIds: string[];
  taskExternalIds: string[];
};

async function json<T>(response: Awaited<ReturnType<APIRequestContext["fetch"]>>): Promise<T> {
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

export async function loginApi(request: APIRequestContext, account: { email: string; password: string }) {
  await json(await request.post("/auth/login", { data: account }));
}

export async function seedAcceptanceJourney(request: APIRequestContext): Promise<Seed> {
  await loginApi(request, accounts.owner);
  const organization = await json<{ id: string }>(await request.post("/admin/organizations", {
    data: { name: "E2E Acceptance Organization", slug: "e2e-acceptance-org" },
  }));
  const project = await json<{ id: string }>(await request.post(`/admin/organizations/${organization.id}/projects`, {
    data: { name: "E2E Quality Project", slug: "e2e-quality-project", project_type: "text_evaluation" },
  }));
  const ingestionProject = await json<{ id: string }>(await request.post(`/admin/organizations/${organization.id}/projects`, {
    data: { name: "E2E Ingestion Project", slug: "e2e-ingestion-project", project_type: "multimodal_evaluation" },
  }));
  const workers = [];
  for (const worker of [
    { display_name: "E2E Annotator", username: "e2e-annotator", ...accounts.annotator, role: "annotator" },
    { display_name: "E2E Reviewer", username: "e2e-reviewer", ...accounts.reviewer, role: "reviewer" },
  ]) {
    workers.push(await json<{ id: string }>(await request.post("/admin/users", {
      data: { ...worker, organization_id: organization.id },
    })));
  }
  for (const [index, project_role] of ["annotator", "reviewer"].entries()) {
    await json(await request.post(`/admin/projects/${project.id}/members`, {
      data: { user_id: workers[index].id, project_role },
    }));
  }
  const rubric = await json<{ id: string }>(await request.post(`/admin/projects/${project.id}/rubrics`, {
    data: { name: "E2E Quality Rubric", version: 1, instructions: { title: "Evaluate the response" } },
  }));
  await json(await request.post(`/admin/projects/${project.id}/rubrics/${rubric.id}/criteria`, {
    data: { name: "Quality score", display_order: 0, criterion_type: "numeric_score", is_required: true, minimum_score: 1, maximum_score: 5 },
  }));
  await json(await request.post(`/admin/projects/${project.id}/rubrics/${rubric.id}/criteria`, {
    data: { name: "Final rationale", display_order: 1, criterion_type: "text", is_required: true, configuration: { is_final_rationale: true } },
  }));
  await json(await request.post(`/admin/rubrics/${rubric.id}/publish`));
  await json(await request.patch(`/admin/projects/${project.id}/settings`, {
    data: { required_annotations_per_task: 1, review_required: true, completion_policy: "all_assigned", rejected_evaluations_count_as_valid: false },
  }));

  const assignmentIds: string[] = [];
  const taskExternalIds: string[] = [];
  for (let index = 1; index <= 12; index += 1) {
    const external_id = `e2e-task-${String(index).padStart(2, "0")}`;
    const task = await json<{ id: string }>(await request.post(`/admin/projects/${project.id}/tasks`, {
      data: { external_id, task_type: "text", source_payload: { prompt: `Evaluate response ${index}.` }, metadata: { suite: "milestone-10" }, priority: index === 1 ? 10 : 0 },
    }));
    const assignment = await json<{ id: string }>(await request.post(`/admin/tasks/${task.id}/assignments`, {
      data: { annotator_id: workers[0].id },
    }));
    taskExternalIds.push(external_id);
    assignmentIds.push(assignment.id);
  }
  await json(await request.patch(`/admin/projects/${project.id}/status`, { data: { status: "active" } }));
  return { organizationId: organization.id, projectId: project.id, ingestionProjectId: ingestionProject.id, assignmentIds, taskExternalIds };
}
