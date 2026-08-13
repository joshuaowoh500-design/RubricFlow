import { expect, test, type Page } from "@playwright/test";

import { accounts, prepareReviewRecovery, seedAcceptanceJourney, type Seed } from "./support/api";

async function login(page: Page, account: { email: string; password: string }) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password").fill(account.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  const dashboard = account.email.includes("annotator")
    ? /\/annotator(?:\?|$)/
    : account.email.includes("reviewer")
      ? /\/reviewer(?:\?|$)/
      : /\/admin(?:\?|$)/;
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
    for (const section of ["Overview", "Members", "Rubrics", "Task batches", "Tasks", "Assignments", "Evaluations", "Review recovery"]) {
      await expect(page.getByRole("link", { name: section })).toBeVisible();
    }
    await page.getByRole("link", { name: "Tasks" }).click();
    await expect(page.getByText("e2e-task-01")).toBeVisible();
    await expect(page.getByText(/14 total/)).toBeVisible();
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect(page.getByText("e2e-task-01")).toBeVisible();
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
    await expect(page.getByRole("button", { name: "Create new version" })).toBeVisible();
  });

  test("admin creates, filters, reassigns, bulk-creates, and cancels assignments", async ({ page }) => {
    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.projectId}?section=assignments`);
    await expect(page.getByRole("heading", { name: "Assignment administration" })).toBeVisible();
    await page.getByLabel("Task", { exact: true }).selectOption(seed.unassignedTaskIds[0]);
    await page.getByLabel("Annotator", { exact: true }).selectOption(seed.secondAnnotatorId);
    await page.getByRole("button", { name: "Create assignment", exact: true }).click();
    await expect(page.getByText("Assignment created successfully.")).toBeVisible();
    await page.getByLabel("Search assignments").fill("e2e-admin-task-01");
    await page.getByRole("button", { name: "Apply filters" }).click();
    const assignment = page.getByRole("article").filter({ hasText: "e2e-admin-task-01" });
    await expect(assignment).toContainText("E2E Annotator Two");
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
    await expect(page.getByRole("link", { name: "e2e-task-01" })).toBeVisible();
    await page.getByRole("link", { name: "e2e-task-01" }).click();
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

  test("admin recovers an unavailable review and the replacement reviewer receives it", async ({ page, playwright }) => {
    const context = await playwright.request.newContext({
      baseURL: process.env.E2E_API_URL ?? "http://localhost:8000",
    });
    await prepareReviewRecovery(context, seed);
    await context.dispose();

    await login(page, accounts.owner);
    await page.goto(`/admin/projects/${seed.projectId}?section=review-recovery`);
    const recoveryItem = page.getByRole("article").filter({ hasText: "e2e-recovery-task" });
    await expect(recoveryItem).toBeVisible();
    await expect(recoveryItem).toContainText(/Inactive reviewer|ineligible/i);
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
    await login(page, accounts.annotator);
    await page.goto(`/admin/projects/${seed.projectId}`);
    await expect(page).toHaveURL(/\/annotator/);
    await expect(page.getByText("E2E Quality Project")).toHaveCount(0);
    await page.goto("/reviewer");
    await expect(page).toHaveURL(/\/annotator/);
    await login(page, accounts.recoveryReviewer);
    await page.goto(`/admin/projects/${seed.projectId}`);
    await expect(page).toHaveURL(/\/reviewer/);
    await expect(page.getByText("E2E Quality Project")).toHaveCount(0);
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
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login/);
  });
});
