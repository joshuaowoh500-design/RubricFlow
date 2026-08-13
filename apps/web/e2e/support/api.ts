import { expect, type APIRequestContext } from "@playwright/test";

export const accounts = {
  owner: { email: "e2e-owner@example.com", password: "E2EOwnerPassword1!" },
  organizationAdmin: { email: "e2e-org-admin@example.com", password: "E2EWorkerPassword1!" },
  annotator: { email: "e2e-annotator@example.com", password: "E2EWorkerPassword1!" },
  secondAnnotator: { email: "e2e-annotator-two@example.com", password: "E2EWorkerPassword1!" },
  reviewer: { email: "e2e-reviewer@example.com", password: "E2EWorkerPassword1!" },
  recoveryReviewer: { email: "e2e-recovery-reviewer@example.com", password: "E2EWorkerPassword1!" },
} as const;

export type Seed = {
  organizationId: string;
  isolatedOrganizationId: string;
  projectId: string;
  ingestionProjectId: string;
  annotatorId: string;
  secondAnnotatorId: string;
  reviewerId: string;
  recoveryReviewerId: string;
  numericCriterionId: string;
  rationaleCriterionId: string;
  unassignedTaskIds: string[];
  assignmentIds: string[];
  taskExternalIds: string[];
  recoveryEvaluationId?: string;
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
  const isolatedOrganization = await json<{ id: string }>(await request.post("/admin/organizations", {
    data: { name: "E2E Isolated Organization", slug: "e2e-isolated-org" },
  }));
  for (let index = 1; index <= 11; index += 1) {
    await json(await request.post("/admin/organizations", {
      data: {
        name: `E2E Pagination Organization ${String(index).padStart(2, "0")}`,
        slug: `e2e-pagination-org-${String(index).padStart(2, "0")}`,
      },
    }));
  }
  const project = await json<{ id: string }>(await request.post(`/admin/organizations/${organization.id}/projects`, {
    data: { name: "E2E Quality Project", slug: "e2e-quality-project", project_type: "text_evaluation" },
  }));
  const ingestionProject = await json<{ id: string }>(await request.post(`/admin/organizations/${organization.id}/projects`, {
    data: { name: "E2E Ingestion Project", slug: "e2e-ingestion-project", project_type: "multimodal_evaluation" },
  }));
  await json(await request.post("/admin/users", {
    data: { display_name: "E2E Organization Admin", username: "e2e-org-admin", ...accounts.organizationAdmin, role: "admin", organization_id: organization.id },
  }));
  const workers = [];
  for (const worker of [
    { display_name: "E2E Annotator", username: "e2e-annotator", ...accounts.annotator, role: "annotator" },
    { display_name: "E2E Annotator Two", username: "e2e-annotator-two", ...accounts.secondAnnotator, role: "annotator" },
    { display_name: "E2E Reviewer", username: "e2e-reviewer", ...accounts.reviewer, role: "reviewer" },
    { display_name: "E2E Recovery Reviewer", username: "e2e-recovery-reviewer", ...accounts.recoveryReviewer, role: "reviewer" },
  ]) {
    workers.push(await json<{ id: string }>(await request.post("/admin/users", {
      data: { ...worker, organization_id: organization.id },
    })));
  }
  for (const [index, project_role] of ["annotator", "annotator", "reviewer"].entries()) {
    await json(await request.post(`/admin/projects/${project.id}/members`, {
      data: { user_id: workers[index].id, project_role },
    }));
  }
  const rubric = await json<{ id: string }>(await request.post(`/admin/projects/${project.id}/rubrics`, {
    data: { name: "E2E Quality Rubric", version: 1, instructions: { title: "Evaluate the response" } },
  }));
  const numericCriterion = await json<{ id: string }>(await request.post(`/admin/projects/${project.id}/rubrics/${rubric.id}/criteria`, {
    data: { name: "Quality score", display_order: 0, criterion_type: "numeric_score", is_required: true, minimum_score: 1, maximum_score: 5 },
  }));
  const rationaleCriterion = await json<{ id: string }>(await request.post(`/admin/projects/${project.id}/rubrics/${rubric.id}/criteria`, {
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
  const unassignedTaskIds: string[] = [];
  for (const external_id of ["e2e-admin-task-01", "e2e-admin-task-02"]) {
    const task = await json<{ id: string }>(await request.post(`/admin/projects/${project.id}/tasks`, {
      data: { external_id, task_type: "text", source_payload: { prompt: `Administer ${external_id}.` }, metadata: { suite: "milestone-10" }, priority: 0 },
    }));
    unassignedTaskIds.push(task.id);
  }
  return {
    organizationId: organization.id,
    isolatedOrganizationId: isolatedOrganization.id,
    projectId: project.id,
    ingestionProjectId: ingestionProject.id,
    annotatorId: workers[0].id,
    secondAnnotatorId: workers[1].id,
    reviewerId: workers[2].id,
    recoveryReviewerId: workers[3].id,
    numericCriterionId: numericCriterion.id,
    rationaleCriterionId: rationaleCriterion.id,
    unassignedTaskIds,
    assignmentIds,
    taskExternalIds,
  };
}

export async function prepareReviewRecovery(request: APIRequestContext, seed: Seed): Promise<string> {
  await loginApi(request, accounts.owner);
  const task = await json<{ id: string }>(await request.post(`/admin/projects/${seed.projectId}/tasks`, {
    data: { external_id: "e2e-recovery-task", task_type: "text", source_payload: { prompt: "Exercise review recovery." }, metadata: { suite: "milestone-10" }, priority: 0 },
  }));
  const assignment = await json<{ id: string }>(await request.post(`/admin/tasks/${task.id}/assignments`, {
    data: { annotator_id: seed.annotatorId },
  }));
  await loginApi(request, accounts.annotator);
  const evaluation = await json<{ id: string; version: number }>(await request.post(`/annotator/assignments/${assignment.id}/evaluation`));
  const saved = await json<{ version: number }>(await request.put(`/annotator/evaluations/${evaluation.id}/responses`, {
    data: {
      version: evaluation.version,
      responses: [
        { criterion_id: seed.numericCriterionId, numeric_value: 5 },
        { criterion_id: seed.rationaleCriterionId, text_value: "Recovery acceptance rationale." },
      ],
    },
  }));
  await json(await request.post(`/annotator/evaluations/${evaluation.id}/submit`, { data: { version: saved.version } }));
  await loginApi(request, accounts.owner);
  await json(await request.patch(`/admin/users/${seed.reviewerId}/status`, { data: { is_active: false } }));
  await json(await request.post(`/admin/projects/${seed.projectId}/members`, {
    data: { user_id: seed.recoveryReviewerId, project_role: "reviewer" },
  }));
  return evaluation.id;
}

export async function verifyAcceptanceIntegrity(request: APIRequestContext, seed: Seed): Promise<void> {
  await loginApi(request, accounts.owner);
  const tasks = await json<{ items: Array<{ id: string; external_id: string; status: string }> }>(
    await request.get(`/admin/projects/${seed.projectId}/tasks?page_size=100`),
  );
  expect(seed.taskExternalIds.every((externalId) => tasks.items.some((task) => task.external_id === externalId))).toBe(true);

  const assignments = await json<{ items: Array<{ id: string; task_id: string; annotator_id: string; status: string }> }>(
    await request.get(`/admin/projects/${seed.projectId}/assignments?page_size=100`),
  );
  const activeAssignments = assignments.items.filter((assignment) => ["assigned", "in_progress", "returned"].includes(assignment.status));
  expect(new Set(activeAssignments.map((assignment) => `${assignment.task_id}:${assignment.annotator_id}`)).size).toBe(activeAssignments.length);
  const assignmentDetail = await json<{ history: unknown[] }>(
    await request.get(`/admin/assignments/${seed.assignmentIds[0]}`),
  );
  expect(assignmentDetail.history.length).toBeGreaterThan(0);

  const evaluations = await json<{ items: Array<{ id: string; task_external_id: string; status: string; latest_review_status: string | null }> }>(
    await request.get(`/admin/projects/${seed.projectId}/evaluations?page_size=100`),
  );
  const accepted = evaluations.items.find((evaluation) => evaluation.task_external_id === "e2e-task-01");
  expect(accepted?.status).toBe("submitted");
  expect(accepted?.latest_review_status).toBe("completed");
  expect(seed.recoveryEvaluationId).toBeTruthy();
  const recoveryReviews = await json<Array<{ status: string }>>(
    await request.get(`/admin/evaluations/${seed.recoveryEvaluationId}/review-assignments`),
  );
  expect(recoveryReviews.filter((review) => ["assigned", "in_review"].includes(review.status))).toHaveLength(1);
  expect(recoveryReviews.some((review) => review.status === "cancelled")).toBe(true);
  const recovery = await json<{ items: Array<{ evaluation_id: string }> }>(
    await request.get(`/admin/projects/${seed.projectId}/review-recovery?page_size=100`),
  );
  expect(recovery.items.some((item) => item.evaluation_id === seed.recoveryEvaluationId)).toBe(false);
}
