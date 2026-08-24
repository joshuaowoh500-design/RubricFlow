import { expect, type APIRequestContext } from "@playwright/test";

export type TestAccount = {
  email: string;
  password: string;
  expectedDashboard: "/admin" | "/annotator" | "/reviewer";
};

export const accounts = {
  owner: { email: "e2e-owner@example.com", password: "E2EOwnerPassword1!", expectedDashboard: "/admin" },
  organizationAdmin: { email: "e2e-org-admin@example.com", password: "E2EWorkerPassword1!", expectedDashboard: "/admin" },
  annotator: { email: "e2e-annotator@example.com", password: "E2EWorkerPassword1!", expectedDashboard: "/annotator" },
  secondAnnotator: { email: "e2e-annotator-two@example.com", password: "E2EWorkerPassword1!", expectedDashboard: "/annotator" },
  reviewer: { email: "e2e-reviewer@example.com", password: "E2EWorkerPassword1!", expectedDashboard: "/reviewer" },
  recoveryReviewer: { email: "e2e-recovery-reviewer@example.com", password: "E2EWorkerPassword1!", expectedDashboard: "/reviewer" },
} as const;

function credentials(account: TestAccount) {
  return { email: account.email, password: account.password };
}

export type Seed = {
  organizationId: string;
  isolatedOrganizationId: string;
  isolatedProjectId: string;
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
  primaryReviewId?: string;
  recoveryEvaluationId?: string;
  exportId?: string;
};

async function json<T>(response: Awaited<ReturnType<APIRequestContext["fetch"]>>): Promise<T> {
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

export async function loginApi(request: APIRequestContext, account: TestAccount) {
  await json(await request.post("/auth/login", {
    data: { email: account.email, password: account.password },
  }));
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
  const isolatedProject = await json<{ id: string }>(await request.post(`/admin/organizations/${isolatedOrganization.id}/projects`, {
    data: { name: "E2E Isolated Project", slug: "e2e-isolated-project", project_type: "text_evaluation" },
  }));
  for (let index = 1; index <= 8; index += 1) {
    await json(await request.post(`/admin/projects/${ingestionProject.id}/tasks`, {
      data: {
        external_id: `e2e-removal-page-${String(index).padStart(2, "0")}`,
        task_type: "multimodal",
        source_payload: {
          media: {
            items: [
              { id: "source-image", label: "Source image", media_type: "image", url: `https://media.example.test/page-${index}.png` },
              { id: "response-text", label: "Response text", media_type: "text", text: `Pagination fixture ${index}.` },
            ],
          },
        },
        metadata: { suite: "milestone-10", purpose: "page-correction" },
        priority: 0,
      },
    }));
  }
  await json(await request.post("/admin/users", {
    data: { display_name: "E2E Organization Admin", username: "e2e-org-admin", ...credentials(accounts.organizationAdmin), role: "admin", organization_id: organization.id },
  }));
  const workers = [];
  for (const worker of [
    { display_name: "E2E Annotator", username: "e2e-annotator", ...credentials(accounts.annotator), role: "annotator" },
    { display_name: "E2E Annotator Two", username: "e2e-annotator-two", ...credentials(accounts.secondAnnotator), role: "annotator" },
    { display_name: "E2E Reviewer", username: "e2e-reviewer", ...credentials(accounts.reviewer), role: "reviewer" },
    { display_name: "E2E Recovery Reviewer", username: "e2e-recovery-reviewer", ...credentials(accounts.recoveryReviewer), role: "reviewer" },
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
    isolatedProjectId: isolatedProject.id,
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
  const evaluation = await json<{
    id: string;
    version: number;
    rubric: { criteria: Array<{ id: string; name: string }> };
  }>(await request.post(`/annotator/assignments/${assignment.id}/evaluation`));
  const numericCriterion = evaluation.rubric.criteria.find((criterion) => criterion.name === "Quality score");
  const rationaleCriterion = evaluation.rubric.criteria.find((criterion) => criterion.name === "Final rationale");
  expect(numericCriterion).toBeTruthy();
  expect(rationaleCriterion).toBeTruthy();
  const saved = await json<{ version: number }>(await request.put(`/annotator/evaluations/${evaluation.id}/responses`, {
    data: {
      version: evaluation.version,
      responses: [
        { criterion_id: numericCriterion!.id, numeric_value: 5 },
        { criterion_id: rationaleCriterion!.id, text_value: "Recovery acceptance rationale." },
      ],
    },
  }));
  await json(await request.post(`/annotator/evaluations/${evaluation.id}/submit`, { data: { version: saved.version } }));
  await loginApi(request, accounts.owner);
  await json(await request.patch(`/admin/users/${seed.reviewerId}/status`, { data: { is_active: false } }));
  return evaluation.id;
}

export async function enableRecoveryReviewer(request: APIRequestContext, seed: Seed): Promise<void> {
  await loginApi(request, accounts.owner);
  await json(await request.post(`/admin/projects/${seed.projectId}/members`, {
    data: { user_id: seed.recoveryReviewerId, project_role: "reviewer" },
  }));
}

export async function verifyAcceptanceIntegrity(request: APIRequestContext, seed: Seed): Promise<void> {
  await loginApi(request, accounts.owner);
  const organizations = await json<{ items: Array<{ id: string; name: string }> }>(
    await request.get("/admin/organizations?page_size=100&search=E2E%20Acceptance"),
  );
  expect(organizations.items).toEqual(expect.arrayContaining([
    expect.objectContaining({ id: seed.organizationId, name: "E2E Acceptance Organization" }),
  ]));
  const project = await json<{ id: string; name: string }>(
    await request.get(`/admin/projects/${seed.projectId}`),
  );
  expect(project).toMatchObject({ id: seed.projectId, name: "E2E Quality Project" });
  const organizationMemberships = await json<{
    items: Array<{ user_id: string; membership_role: string; is_active: boolean }>;
  }>(
    await request.get(`/admin/organizations/${seed.organizationId}/members?membership_status=all&page_size=100`),
  );
  expect(organizationMemberships.items).toEqual(expect.arrayContaining([
    expect.objectContaining({ user_id: seed.annotatorId, membership_role: "annotator", is_active: true }),
    expect.objectContaining({ user_id: seed.secondAnnotatorId, membership_role: "annotator", is_active: true }),
    expect.objectContaining({ user_id: seed.reviewerId, membership_role: "reviewer", is_active: true }),
    expect.objectContaining({ user_id: seed.recoveryReviewerId, membership_role: "reviewer", is_active: true }),
  ]));
  const memberships = await json<{
    items: Array<{ user_id: string; project_role: string; is_active: boolean }>;
  }>(
    await request.get(`/admin/projects/${seed.projectId}/members?membership_status=all&page_size=100`),
  );
  expect(memberships.items).toEqual(expect.arrayContaining([
    expect.objectContaining({ user_id: seed.annotatorId, project_role: "annotator", is_active: true }),
    expect.objectContaining({ user_id: seed.secondAnnotatorId, project_role: "annotator", is_active: true }),
    expect.objectContaining({ user_id: seed.reviewerId, project_role: "reviewer", is_active: true }),
    expect.objectContaining({ user_id: seed.recoveryReviewerId, project_role: "reviewer", is_active: true }),
  ]));
  const rubrics = await json<Array<{ version: number; status: string }>>(
    await request.get(`/admin/projects/${seed.projectId}/rubrics`),
  );
  expect(rubrics).toEqual(expect.arrayContaining([
    expect.objectContaining({ version: 2, status: "published" }),
  ]));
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

  const evaluations = await json<{ items: Array<{ id: string; task_external_id: string; status: string; review_status: string | null }> }>(
    await request.get(`/admin/projects/${seed.projectId}/evaluations?page_size=100`),
  );
  const accepted = evaluations.items.find((evaluation) => evaluation.task_external_id === "e2e-task-01");
  expect(accepted?.status).toBe("submitted");
  expect(accepted?.review_status).toBe("completed");
  const acceptedDetail = await json<{ audit_events: unknown[] }>(
    await request.get(`/admin/evaluations/${accepted!.id}`),
  );
  expect(acceptedDetail.audit_events.length).toBeGreaterThan(0);
  const acceptedReviews = await json<Array<{ status: string; decision: string | null }>>(
    await request.get(`/admin/evaluations/${accepted!.id}/review-assignments`),
  );
  expect(acceptedReviews).toEqual(expect.arrayContaining([
    expect.objectContaining({ status: "completed", decision: "approved" }),
  ]));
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
