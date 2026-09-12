import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import {
  accounts,
  enableRecoveryReviewer,
  loginApi,
  prepareReviewRecovery,
  seedAcceptanceJourney,
  type Seed,
  type TestAccount,
  verifyAcceptanceIntegrity,
} from "./support/api";

async function login(page: Page, account: TestAccount) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password").fill(account.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  const dashboard = new RegExp(`${account.expectedDashboard}(?:\\?|$)`);
  await expect(page).toHaveURL(dashboard);
}

test.describe.serial("Mandatory Milestone 10 acceptance journey", () => {
  let seed: Seed;

  test.beforeAll(async ({ playwright }) => {
    const context = await playwright.request.newContext({
      baseURL: process.env.E2E_API_URL ?? "http://localhost:8000",
    });
    seed = await seedAcceptanceJourney(context);
    await context.dispose();
  });

  test("admin can navigate the operational workspace and observe deterministic pagination", async ({ page }) => {
    await login(page, accounts.owner);
    const primaryNavigation = page.getByRole("navigation", { name: "Primary navigation" });
    await expect(primaryNavigation).toBeVisible();
    for (const name of ["Home", "Organizations", "Workforce", "Account"]) {
      await expect(primaryNavigation.getByRole("link", { name, exact: true })).toBeVisible();
    }
    await page.goto(`/admin/projects/${seed.projectId}`);
    await expect(page.getByRole("heading", { name: "E2E Quality Project" })).toBeVisible();
    for (const section of ["Overview", "Members", "Rubrics", "Task batches", "Tasks", "Assignments", "Evaluations", "Review recovery", "Exports"]) {
      await expect(page.getByRole("link", { name: section })).toBeVisible();
    }
    await page.getByRole("link", { name: "Tasks" }).click();
    await expect(page.getByText("e2e-task-01")).toBeVisible();
    await expect(page.getByText(/14 total/)).toBeVisible();
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect(page.getByText("e2e-task-01")).toBeVisible();
  });

  test("owner creates an organization and observes readiness blocking on a new project", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto("/admin/organizations");
    await page.getByLabel("Organization name").fill("E2E Browser Organization");
    await page.getByLabel("Organization slug").fill("e2e-browser-organization");
    await page.getByRole("button", { name: "Create", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Organization projects" })).toBeVisible();
    await page.getByLabel("Project name").fill("E2E Browser Project");
    await page.getByLabel("Project slug").fill("e2e-browser-project");
    await page.getByLabel("Project type").selectOption("text_evaluation");
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(page.getByRole("heading", { name: "E2E Browser Project" })).toBeVisible();
    await expect(page.getByText(/Complete \d+ required step\(s\) before activation/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Activate project" })).toBeDisabled();
  });

  test("admin list pagination, search, URL state, reload, and browser history remain coherent", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto("/admin/organizations?page=invalid&pageSize=999");
    await expect(page).toHaveURL(/\/admin\/organizations\?pageSize=100$/);
    await expect(page.getByText(/Page 1 of 1/)).toBeVisible();
    await page.goto("/admin/organizations?pageSize=10");
    await expect(page.getByText(/Page 1 of 2/)).toBeVisible();
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByText(/Page 2 of 2/)).toBeVisible();
    await expect(page).toHaveURL(/page=2/);
    await page.reload();
    await expect(page.getByText(/Page 2 of 2/)).toBeVisible();
    await page
      .getByRole("navigation", { name: "Primary navigation" })
      .getByRole("link", { name: "Home", exact: true })
      .click();
    await expect(page).toHaveURL(/\/admin(?:\?|$)/);
    await page.goBack();
    await expect(page.getByText(/Page 2 of 2/)).toBeVisible();
    await page.goForward();
    await expect(page).toHaveURL(/\/admin(?:\?|$)/);
    await page.goBack();
    await expect(page.getByText(/Page 2 of 2/)).toBeVisible();
    await page.getByRole("button", { name: "Previous" }).click();
    await expect(page.getByText(/Page 1 of 2/)).toBeVisible();
    await page.getByLabel("Search organizations").fill("Pagination Organization 01");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.getByLabel("Organization").getByRole("option", { name: "E2E Pagination Organization 01" })).toHaveCount(1);
    await expect(page).toHaveURL(/search=Pagination/);
  });

  test("owner manages workforce lifecycle, roles, search, filters, and project membership", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto(`/admin/workforce?organization_id=${seed.organizationId}&project_id=${seed.projectId}`);
    const createAccount = async (
      displayName: string,
      username: string,
      role: "admin" | "annotator" | "reviewer",
      expectedRole: string,
    ) => {
      await page.getByLabel("Display name").fill(displayName);
      await page.getByLabel("Username", { exact: true }).fill(username);
      await page.getByLabel("Email address").fill(`${username}@example.com`);
      await page.getByLabel("Temporary password").fill("E2ETemporaryPassword1!");
      await page.getByLabel("New account role").selectOption(role);
      await page.getByRole("button", { name: "Create account" }).click();
      await expect(page.getByRole("status")).toContainText(`${expectedRole} account created`);
    };
    await createAccount("E2E Temporary Worker", "e2e-temporary-worker", "annotator", "Annotator");
    await createAccount("E2E Temporary Reviewer", "e2e-temporary-reviewer", "reviewer", "Reviewer");
    await createAccount("E2E Temporary Admin", "e2e-temporary-admin", "admin", "Organization Admin");
    await page.getByLabel("Search users").fill("temporary worker");
    await page.getByLabel("Filter by role").selectOption("annotator");
    await page.getByRole("button", { name: "Apply" }).click();
    let row = page.getByRole("row").filter({ hasText: "E2E Temporary Worker" });
    await expect(row).toContainText("e2e-temporary-worker@example.com");
    let roleUpdate = page.waitForResponse(
      (response) => response.url().endsWith("/role") && response.request().method() === "PATCH",
    );
    page.once("dialog", (dialog) => dialog.accept());
    await row.getByLabel("Account role for E2E Temporary Worker").selectOption("reviewer");
    expect((await roleUpdate).ok()).toBe(true);
    await expect(page.getByRole("status")).toContainText("Account role updated");
    await page.getByLabel("Filter by role").selectOption("reviewer");
    await page.getByRole("button", { name: "Apply" }).click();
    row = page.getByRole("row").filter({ hasText: "E2E Temporary Worker" });
    await expect(row.getByLabel("Account role for E2E Temporary Worker")).toHaveValue("reviewer");
    roleUpdate = page.waitForResponse(
      (response) => response.url().endsWith("/role") && response.request().method() === "PATCH",
    );
    page.once("dialog", (dialog) => dialog.accept());
    await row.getByLabel("Account role for E2E Temporary Worker").selectOption("annotator");
    expect((await roleUpdate).ok()).toBe(true);
    await page.getByLabel("Filter by role").selectOption("annotator");
    await page.getByRole("button", { name: "Apply" }).click();
    row = page.getByRole("row").filter({ hasText: "E2E Temporary Worker" });
    await expect(row.getByLabel("Account role for E2E Temporary Worker")).toHaveValue("annotator");
    await row.getByRole("button", { name: "Add to project" }).click();
    await expect(page.getByRole("status")).toContainText("Project membership added");
    await row.getByRole("button", { name: "Edit" }).click();
    const displayNameInput = page.getByLabel("Display name for e2e-temporary-worker");
    await displayNameInput.fill("E2E Temporary Annotator");
    await displayNameInput.locator("xpath=ancestor::tr").getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("status")).toContainText("User information updated");
    await page.getByLabel("Search users").fill("");
    await page.getByRole("button", { name: "Apply" }).click();
    const updatedRow = page.getByRole("row").filter({ hasText: "E2E Temporary Annotator" });
    page.once("dialog", (dialog) => dialog.accept());
    await updatedRow.getByRole("button", { name: "Deactivate" }).click();
    await expect(page.getByRole("status")).toContainText("Account deactivated");
    await page.getByLabel("Filter by account status").selectOption("inactive");
    await page.getByRole("button", { name: "Apply" }).click();
    const inactiveRow = page.getByRole("row").filter({ hasText: "E2E Temporary Annotator" });
    await expect(inactiveRow).toContainText("Inactive");
    page.once("dialog", (dialog) => dialog.accept());
    await inactiveRow.getByRole("button", { name: "Remove user" }).click();
    await expect(page.getByRole("status")).toContainText("User removed from the workforce");
  });

  test("organization admin stays within authorized organization and project context", async ({ page }) => {
    await login(page, accounts.organizationAdmin);
    await page.getByRole("link", { name: "Organizations", exact: true }).click();
    const organizationSelector = page.getByLabel("Organization", { exact: true });
    await expect(organizationSelector.getByRole("option", { name: "E2E Acceptance Organization" })).toHaveCount(1);
    await expect(organizationSelector.getByRole("option", { name: "E2E Isolated Organization" })).toHaveCount(0);
    await page.goto(`/admin/organizations/${seed.organizationId}/projects`);
    await expect(page.getByRole("link", { name: "E2E Quality Project" })).toBeVisible();
    await page.getByRole("link", { name: "E2E Quality Project" }).click();
    await expect(page.getByRole("heading", { name: "E2E Quality Project" })).toBeVisible();
    await page.goto(`/admin/organizations/${seed.isolatedOrganizationId}/projects`);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.getByText("E2E Isolated Organization")).toHaveCount(0);
  });

  test("admin ingestion enforces structured-media validation and published rubric lifecycle boundaries", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.ingestionProjectId}?section=tasks`);
    await page.getByRole("button", { name: "Create task" }).click();
    await expect(page.getByRole("alert").first()).toBeVisible();
    await page.getByLabel("External ID", { exact: true }).fill("browser-ingested-task");
    await page.getByLabel("Media 1 type").selectOption("image");
    await page.getByLabel("Media 2 type").selectOption("text");
    await page.getByLabel("Media 2 text").fill("Representative text response.");
    await page.getByLabel("Media 1 HTTPS URL").fill("http://insecure.example.test/image.png");
    await page.getByRole("button", { name: "Create task" }).click();
    await expect(page.getByLabel("Media 1 HTTPS URL").locator("..").getByRole("alert")).toContainText("HTTPS");
    await page.getByLabel("Media 1 HTTPS URL").fill("https://media.example.test/image.png");
    await page.getByRole("button", { name: "Create task" }).click();
    await expect(page.getByText("browser-ingested-task")).toBeVisible();
    await page.goto(`/admin/projects/${seed.projectId}?section=rubrics`);
    await expect(page.getByText("E2E Quality Rubric")).toBeVisible();
    await expect(page.getByText("Published", { exact: true })).toBeVisible();
    await expect(page.getByText("Editing allowed: No")).toBeVisible();
    await page.getByRole("button", { name: "Create new version" }).click();
    await expect(page.getByRole("heading", { name: "Rubric details · v2" })).toBeVisible();
    await page.getByLabel("Rubric description").fill("Browser-verified rubric version.");
    await page.getByLabel("Evaluation instructions").fill("Score the response using every required criterion.");
    await page.getByLabel("Playback guidance").fill("Review all media before scoring.");
    await page.getByLabel("Rejection guidance").fill("Reject only when the task cannot be evaluated.");
    await page.getByRole("button", { name: "Add rejection reason" }).click();
    await page.getByLabel("Reason value").fill("invalid_media");
    await page.getByLabel("Display label").fill("Invalid media");
    await page.getByRole("button", { name: "Save rubric settings" }).click();
    const criterionForm = page.getByRole("heading", { name: "Add criterion" }).locator("xpath=ancestor::form");
    await criterionForm.getByLabel("Criterion title").fill("Observed issues");
    await criterionForm.getByLabel("Criterion type").selectOption("multi_select");
    await criterionForm.getByRole("button", { name: "Add option" }).click();
    await criterionForm.getByLabel("Option 1").fill("None");
    await criterionForm.getByRole("button", { name: "Add option" }).click();
    await criterionForm.getByLabel("Option 2").fill("Unsupported claim");
    await criterionForm.getByLabel("Exclusive option").first().check();
    await criterionForm.getByLabel("Response is required").uncheck();
    await criterionForm.getByRole("button", { name: "Add criterion" }).click();
    const moveObservedIssues = page.getByLabel("Move Observed issues up");
    await expect(moveObservedIssues).toBeVisible();
    await moveObservedIssues.click();
    await page.getByRole("button", { name: "Publish draft" }).click();
    await expect(page.getByText("Editing allowed: No")).toBeVisible();
  });

  test("admin creates an atomic media batch then edits, cancels, and removes pending tasks", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.ingestionProjectId}?section=tasks`);
    await page.getByRole("button", { name: "Task batch" }).click();
    const batchForm = page.getByRole("button", { name: "Create batch atomically" }).locator("xpath=ancestor::form");
    await batchForm.getByLabel("Batch name").fill("E2E Browser Batch");
    await batchForm.getByRole("button", { name: "Create batch atomically" }).click();
    await expect(batchForm.getByRole("alert").first()).toBeVisible();
    const firstEntry = batchForm.getByRole("heading", { name: "Task 1" }).locator("xpath=../..");
    await firstEntry.getByLabel("External ID").fill("e2e-batch-task-01");
    await firstEntry.getByLabel("Media 1 type").selectOption("image");
    await firstEntry.getByLabel("Media 1 HTTPS URL").fill("https://media.example.test/batch-01.png");
    await firstEntry.getByLabel("Media 2 type").selectOption("text");
    await firstEntry.getByLabel("Media 2 text").fill("Batch text response one.");
    await batchForm.getByRole("button", { name: "Add task entry" }).click();
    const secondEntry = batchForm.getByRole("heading", { name: "Task 2" }).locator("xpath=../..");
    await secondEntry.getByLabel("External ID").fill("e2e-batch-task-02");
    await secondEntry.getByLabel("Media 1 type").selectOption("video");
    await secondEntry.getByLabel("Media 1 HTTPS URL").fill("https://media.example.test/batch-02.mp4");
    await secondEntry.getByLabel("Media 2 type").selectOption("text");
    await secondEntry.getByLabel("Media 2 text").fill("Batch text response two.");
    await batchForm.getByRole("button", { name: "Create batch atomically" }).click();
    await expect(page.getByText("2 of 2 tasks created successfully.")).toBeVisible();

    const firstTask = page.getByRole("article").filter({ hasText: "e2e-batch-task-01" });
    await firstTask.getByRole("button", { name: "Edit" }).click();
    await firstTask.getByLabel("Priority").fill("7");
    await firstTask.getByRole("button", { name: "Save task" }).click();
    await expect(firstTask.getByRole("button", { name: "Save task" })).toHaveCount(0);
    await firstTask.getByRole("button", { name: "Cancel" }).click();
    await expect(firstTask).toContainText("Cancelled");
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByText("Page 2 of 2")).toBeVisible();
    const finalPageTask = page.getByRole("article").filter({ hasText: "e2e-batch-task-02" });
    await finalPageTask.getByRole("button", { name: "Remove" }).click();
    await expect(page.getByText("Page 1 of 1")).toBeVisible();
    const secondTask = page.getByRole("article").filter({ hasText: "e2e-removal-page-01" });
    await secondTask.getByRole("button", { name: "Remove" }).click();
    await expect(secondTask).toHaveCount(0);
  });

  test("admin creates, filters, reassigns, bulk-creates, and cancels assignments", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.projectId}?section=assignments`);
    await expect(page.getByRole("heading", { name: "Assignment administration" })).toBeVisible();
    await page.getByLabel("Task", { exact: true }).selectOption(seed.unassignedTaskIds[0]);
    await page.getByLabel("Annotator", { exact: true }).selectOption(seed.secondAnnotatorId);
    await page.getByLabel("Assignment expiration").fill("2030-01-01T00:00");
    await page.getByRole("button", { name: "Create assignment", exact: true }).click();
    await expect(page.getByText("Assignment created successfully.")).toBeVisible();
    await page.getByLabel("Search assignments").fill("e2e-admin-task-01");
    await page.getByRole("button", { name: "Apply filters" }).click();
    const assignment = page.getByRole("article").filter({ hasText: "e2e-admin-task-01" });
    await expect(assignment).toContainText("E2E Annotator Two");
    await assignment.getByRole("button", { name: "e2e-admin-task-01" }).click();
    await expect(page.getByLabel("Assignment detail")).toContainText("expires Jan 1, 2030, 12:00 AM");
    await assignment.getByLabel("Reassign e2e-admin-task-01").selectOption(seed.annotatorId);
    page.once("dialog", (dialog) => dialog.accept());
    await assignment.getByRole("button", { name: "Reassign" }).click();
    await expect(page.getByText("Assignment reassigned; the prior assignment remains in history as cancelled.")).toBeVisible();

    await page.getByLabel("Search assignments").fill("");
    await page.getByRole("button", { name: "Apply filters" }).click();
    await page.getByRole("checkbox", { name: "e2e-admin-task-02" }).check();
    await page.getByRole("checkbox", { name: /E2E Annotator Two/ }).check();
    await page.getByRole("button", { name: "Create bulk assignments" }).click();
    await expect(page.getByText(/1 assignments created successfully/)).toBeVisible();
    await page.getByLabel("Search assignments").fill("e2e-admin-task-02");
    await page.getByRole("button", { name: "Apply filters" }).click();
    const bulkAssignment = page.getByRole("article").filter({ hasText: "e2e-admin-task-02" });
    page.once("dialog", (dialog) => dialog.accept());
    await bulkAssignment.getByRole("button", { name: "Cancel" }).click();
    await expect(page.getByText("Assignment cancelled; historical work was preserved.")).toBeVisible();
  });

  test("annotator queue paginates, refreshes, validates required fields, and submits", async ({ page }) => {
    await login(page, accounts.annotator);
    await expect(page.getByText(/@example\.com/)).toHaveCount(0);
    await page.getByLabel("Queue page size").selectOption("10");
    await expect(page.getByText("Page 1 of 2")).toBeVisible();
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByText("Page 2 of 2")).toBeVisible();
    await page.getByRole("button", { name: "Previous" }).click();
    await expect(page.getByText("Page 1 of 2")).toBeVisible();
    await page.getByRole("button", { name: "Refresh" }).click();
    await page.getByRole("link", { name: "e2e-task-01" }).click();
    await page.getByRole("button", { name: "Submit evaluation" }).click();
    await expect(page.getByText("Complete the highlighted required fields before submitting.")).toBeVisible();
    await page.getByRole("button", { name: "5" }).click();
    await page.getByRole("textbox", { name: "Final rationale" }).fill("The response satisfies the quality standard.");
    await expect(page.getByText("Saved", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Submit evaluation" }).click();
    await expect(page.getByText("Evaluation submitted and locked.")).toBeVisible();
  });

  test("reviewer returns work and the annotator recovers it", async ({ page }) => {
    await login(page, accounts.reviewer);
    const reviewLink = page.getByRole("link", { name: "e2e-task-01" });
    await expect(reviewLink).toBeVisible();
    const reviewHref = await reviewLink.getAttribute("href");
    expect(reviewHref).toMatch(/^\/reviewer\/reviews\/[0-9a-f-]+$/);
    seed.primaryReviewId = reviewHref?.split("/").at(-1);
    await expect(page.getByText(/@example\.com/)).toHaveCount(0);
    await reviewLink.click();
    await page.getByRole("button", { name: "Start review" }).click();
    await page.getByRole("button", { name: "Return for correction" }).click();
    await page.getByLabel("Return reason").fill("Add a more specific rationale.");
    await page.getByRole("button", { name: "Confirm" }).click();
    await expect(page.getByText("Review decision recorded.")).toBeVisible();

    await login(page, accounts.annotator);
    await page.getByLabel("Assignment status").selectOption("returned");
    await expect(page.getByRole("link", { name: "e2e-task-01" })).toBeVisible();
    await page.getByRole("link", { name: "e2e-task-01" }).click();
    await expect(page.getByRole("region", { name: "Reviewer feedback" })).toContainText("Add a more specific rationale.");
    await page.getByRole("textbox", { name: "Final rationale" }).fill("The response is accurate, relevant, and directly answers the prompt.");
    await expect(page.getByText("Saved", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Submit evaluation" }).click();
    await expect(page.getByText("Evaluation submitted and locked.")).toBeVisible();
  });

  test("reviewer approves the corrected evaluation", async ({ page }) => {
    await login(page, accounts.reviewer);
    await page.getByRole("link", { name: "e2e-task-01" }).click();
    await page.getByRole("button", { name: "Start review" }).click();
    await page.getByRole("button", { name: "Approve" }).click();
    await page.getByRole("button", { name: "Confirm" }).click();
    await expect(page.getByText("Review decision recorded.")).toBeVisible();
  });

  test("admin creates and downloads a tenant-scoped canonical JSONL export", async ({ page, playwright }) => {
    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.projectId}?section=exports`);
    await expect(page.getByRole("heading", { name: "Exports", exact: true })).toBeVisible();
    await expect(page.getByText("No exports yet")).toBeVisible();
    await page.getByLabel("Final outcome").selectOption("approved");
    await page.getByRole("button", { name: "Create JSONL export" }).click();
    await expect(page.getByRole("status")).toContainText("Export completed with 1 record(s)");
    const downloadLink = page.getByRole("link", { name: "Download" });
    await expect(downloadLink).toBeVisible();
    const href = await downloadLink.getAttribute("href");
    expect(href).toMatch(/\/admin\/projects\/[0-9a-f-]+\/exports\/[0-9a-f-]+\/download$/);
    seed.exportId = href?.split("/").at(-2);
    const downloadPromise = page.waitForEvent("download");
    await downloadLink.click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/^rubricflow-e2e-quality-project-.*\.jsonl$/);
    const downloadPath = await download.path();
    expect(downloadPath).not.toBeNull();
    const artifact = await readFile(downloadPath!);
    const lines = artifact.toString("utf8").trimEnd().split("\n");
    expect(lines).toHaveLength(1);
    const record = JSON.parse(lines[0]);
    expect(record.schema_version).toBe("1.0");
    expect(record.project.id).toBe(seed.projectId);
    expect(record.provenance.canonical_outcome).toBe("approved");

    const ownerContext = await playwright.request.newContext({
      baseURL: process.env.E2E_API_URL ?? "http://localhost:8000",
    });
    await loginApi(ownerContext, accounts.owner);
    const detail = await ownerContext.get(
      `/admin/projects/${seed.projectId}/exports/${seed.exportId}`,
    );
    expect(detail.ok()).toBe(true);
    const metadata = await detail.json();
    expect(createHash("sha256").update(artifact).digest("hex")).toBe(metadata.checksum);
    expect(artifact.byteLength).toBe(metadata.artifact_size_bytes);
    await ownerContext.dispose();

    const isolatedContext = await playwright.request.newContext({
      baseURL: process.env.E2E_API_URL ?? "http://localhost:8000",
    });
    await loginApi(isolatedContext, accounts.organizationAdmin);
    const denied = await isolatedContext.get(
      `/admin/projects/${seed.isolatedProjectId}/exports/${seed.exportId}`,
    );
    expect(denied.status()).toBe(404);
    await isolatedContext.dispose();
  });

  test("admin recovers an unavailable review and the replacement reviewer receives it", async ({ page, playwright }) => {
    await login(page, accounts.reviewer);
    const context = await playwright.request.newContext({
      baseURL: process.env.E2E_API_URL ?? "http://localhost:8000",
    });
    seed.recoveryEvaluationId = await prepareReviewRecovery(context, seed);

    await page.goto("/reviewer");
    await expect(page).toHaveURL(/\/login/);

    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.projectId}?section=review-recovery`);
    const recoveryItem = page.getByRole("article").filter({ hasText: "e2e-recovery-task" });
    await expect(recoveryItem).toBeVisible();
    await expect(recoveryItem).toContainText("Review assignment cancelled");
    await expect(recoveryItem.getByLabel("Reviewer for e2e-recovery-task").getByRole("option")).toHaveCount(1);
    await expect(recoveryItem.getByRole("button", { name: "Retry automatic assignment" })).toBeDisabled();
    await enableRecoveryReviewer(context, seed);
    await context.dispose();
    await page.getByRole("button", { name: "Refresh state" }).click();
    await recoveryItem.getByLabel("Reviewer for e2e-recovery-task").selectOption(seed.recoveryReviewerId);
    page.once("dialog", (dialog) => dialog.accept());
    await recoveryItem.getByRole("button", { name: /Reviewer/ }).click();
    await expect(page.getByText(/Review reassigned|Reviewer assigned/)).toBeVisible();
    await expect(recoveryItem).toHaveCount(0);

    await login(page, accounts.recoveryReviewer);
    await expect(page.getByRole("link", { name: "e2e-recovery-task" })).toBeVisible();
  });

  test("role and tenant boundaries fail closed without disclosing admin data", async ({ page }) => {
    await login(page, accounts.secondAnnotator);
    await expect(page.getByRole("link", { name: "e2e-task-01" })).toHaveCount(0);
    await page.goto(`/annotator/assignments/${seed.assignmentIds[0]}`);
    await expect(page.getByText("Assignment not found", { exact: true })).toBeVisible();
    await expect(page.getByText("Evaluate response 1.")).toHaveCount(0);
    await login(page, accounts.annotator);
    await page.goto(`/admin/projects/${seed.projectId}`);
    await expect(page).toHaveURL(/\/annotator/);
    await expect(page.getByRole("heading", { name: "Assigned work" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Project navigation" })).toHaveCount(0);
    await page.goto("/reviewer");
    await expect(page).toHaveURL(/\/annotator/);
    await login(page, accounts.recoveryReviewer);
    expect(seed.primaryReviewId).toBeTruthy();
    await page.goto(`/reviewer/reviews/${seed.primaryReviewId}`);
    await expect(page.getByText("Review not found", { exact: true })).toBeVisible();
    await expect(page.getByText("Evaluate response 1.")).toHaveCount(0);
    await page.goto(`/admin/projects/${seed.projectId}`);
    await expect(page).toHaveURL(/\/reviewer/);
    await expect(page.getByRole("heading", { name: "Evaluation review queue" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Project navigation" })).toHaveCount(0);
  });

  test("idle warning can continue a session and renewed inactivity expires it", async ({ page }) => {
    await page.clock.install();
    await login(page, accounts.annotator);
    await page.clock.fastForward("08:00");
    await expect(page.getByRole("dialog")).toContainText("expire in 2 minutes");
    await page.getByRole("button", { name: "Stay signed in" }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    const logoutResponse = page.waitForResponse(
      (response) => response.url().endsWith("/auth/logout") && response.request().method() === "POST",
    );
    await page.clock.fastForward("10:00");
    expect((await logoutResponse).ok()).toBe(true);
    await page.goto("/annotator");
    await expect(page).toHaveURL(/\/login/);
    await login(page, accounts.owner);
    await page.clock.fastForward("10:00");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page).toHaveURL(/\/admin/);
  });

  test("narrow viewport retains landmarks, keyboard access, and primary navigation", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await login(page, accounts.owner);
    const primaryNavigation = page.getByRole("navigation", { name: "Primary navigation" });
    await expect(primaryNavigation).toBeVisible();
    const homeLink = primaryNavigation.getByRole("link", { name: "Home", exact: true });
    const organizationsLink = primaryNavigation.getByRole("link", { name: "Organizations", exact: true });
    await homeLink.focus();
    await expect(homeLink).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(organizationsLink).toBeFocused();
    await organizationsLink.click();
    await expect(page.getByRole("heading", { name: /Organizations/i })).toBeVisible();

    await page.goto(`/admin/projects/${seed.projectId}`);
    await expect(page.getByRole("navigation", { name: "Project sections" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Tasks", exact: true })).toBeVisible();

    await login(page, accounts.annotator);
    await expect(page.getByRole("heading", { name: "Assigned work" })).toBeVisible();
    await page.getByRole("link", { name: "e2e-task-02" }).click();
    await expect(page.getByRole("heading", { name: "e2e-task-02", level: 1 })).toBeVisible();

    await login(page, accounts.recoveryReviewer);
    await expect(page.getByRole("heading", { name: "Evaluation review queue" })).toBeVisible();
    await page.getByRole("link", { name: "e2e-recovery-task" }).click();
    await expect(page.getByRole("heading", { name: "Review evaluation" })).toBeVisible();

    await login(page, accounts.owner);
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login/);
  });

  test("persisted workflow state preserves history, uniqueness, and recovery invariants", async ({ playwright }) => {
    const context = await playwright.request.newContext({
      baseURL: process.env.E2E_API_URL ?? "http://localhost:8000",
    });
    await verifyAcceptanceIntegrity(context, seed);
    await context.dispose();
  });
});
