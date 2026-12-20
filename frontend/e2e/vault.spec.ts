import { expect, test } from "@playwright/test";

test.describe("Personal Data Intelligence Vault E2E", () => {
  test("complete authenticated user journey across upload, search, RAG chat, collections, analytics, and audit", async ({
    page,
  }) => {
    const uniqueEmail = `e2e-${Date.now()}@example.com`;
    const password = "StrongPassword123!";

    // 1. Unauthenticated access redirects to login
    await page.goto("/documents");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("button", { name: /sign in/i })).toBeVisible();

    // 2. Register a brand-new user account
    await page.getByRole("link", { name: /create an account/i }).click();
    await expect(page).toHaveURL(/\/register$/);

    await page.getByLabel(/full name/i).fill("E2E Architect");
    await page.getByLabel(/email address/i).fill(uniqueEmail);
    await page.getByLabel(/^password$/i).fill(password);
    await page.getByRole("button", { name: /create account/i }).click();

    // Redirected to Dashboard
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByText(/E2E Architect/)).toBeVisible();

    // 3. Upload a real Markdown document & wait for real extraction + BGE embedding completion
    await page.getByRole("link", { name: /my documents/i }).click();
    await expect(page).toHaveURL(/\/documents$/);

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: "vault_architecture.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(
        "# Intelligence Vault Architecture\n\n" +
          "The platform stores 384-dimensional embeddings in PostgreSQL using pgvector HNSW cosine distance indexing.\n\n" +
          "Hybrid search combines semantic similarity with PostgreSQL full-text ranking and RRF fusion."
      ),
    });

    await expect(page.getByRole("link", { name: "vault_architecture" }).first()).toBeVisible({
      timeout: 25_000,
    });

    // Poll / refresh list until background ingestion marks document completed
    await expect(async () => {
      await page.reload();
      await expect(page.getByText("completed", { exact: true }).first()).toBeVisible();
    }).toPass({ timeout: 45_000, intervals: [2000] });

    // 4. Open Document Details & generate AI summaries + category
    await page.getByRole("link", { name: "vault_architecture" }).first().click();
    await expect(page).toHaveURL(/\/documents\/.+$/);
    await expect(page.getByText(/384-dimensional embeddings/i).first()).toBeVisible();

    await page.getByRole("button", { name: /generate summaries/i }).click();
    await expect(page.getByText(/modular monolith architecture/i).first()).toBeVisible({
      timeout: 20_000,
    });

    // 5. Run Smart Search (Hybrid mode)
    await page.getByRole("link", { name: /smart search/i }).click();
    await expect(page).toHaveURL(/\/search$/);

    await page
      .getByPlaceholder(/ask a conceptual question/i)
      .fill("pgvector HNSW cosine distance");
    await page.getByRole("button", { name: /^search$/i }).click();
    await expect(page.getByText(/Found \d+ relevant snippet/i)).toBeVisible({ timeout: 15_000 });

    // 6. Ask AI Assistant & verify grounded citation
    await page.getByRole("link", { name: /ai assistant/i }).click();
    await expect(page).toHaveURL(/\/assistant$/);

    await page
      .getByPlaceholder(/ask a question or follow up/i)
      .fill("How does the vault store embeddings?");
    await page.getByRole("button", { name: /send/i }).click();

    await expect(
      page.getByText(/stores 384-dimensional embeddings in PostgreSQL with pgvector/i).first()
    ).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole("button", { name: /sources \(1\)/i })).toBeVisible();

    // 7. Chat History persists the conversation
    await page.getByRole("link", { name: /chat history/i }).click();
    await expect(page).toHaveURL(/\/history$/);
    await expect(page.getByText(/How does the vault store embeddings/i).first()).toBeVisible();

    // 8. Collections creation
    await page.getByRole("link", { name: /collections/i }).click();
    await expect(page).toHaveURL(/\/collections$/);
    await page.getByRole("button", { name: /new collection/i }).click();
    await page.getByPlaceholder(/q4 financial reports/i).fill("Core Specs");
    await page.getByRole("button", { name: /^create$/i }).click();
    await expect(page.getByText("Core Specs").first()).toBeVisible();

    // 9. Analytics displays live DB counts (1 completed document)
    await page.getByRole("link", { name: /analytics/i }).click();
    await expect(page).toHaveURL(/\/analytics$/);
    await expect(page.getByRole("heading", { name: /vault analytics/i })).toBeVisible();
    await expect(page.getByText(/1 ready · 0 failed/i)).toBeVisible();

    // 10. Settings & Profile audit trail + Sign out
    await page.getByRole("link", { name: /settings/i }).click();
    await expect(page).toHaveURL(/\/settings$/);
    await page.getByPlaceholder(/custom category name/i).fill("Architecture Notes");
    await page.getByRole("button", { name: /^add$/i }).click();
    await expect(page.getByText(/Architecture Notes/).first()).toBeVisible();

    await page.getByRole("link", { name: /profile & audit/i }).click();
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByText(/auth\.register/i).first()).toBeVisible();

    await page.getByRole("button", { name: /sign out/i }).click();
    await expect(page).toHaveURL(/\/login$/);
  });
});
