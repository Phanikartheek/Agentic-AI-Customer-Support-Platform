import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

function loadRootEnv(): Record<string, string> {
  const envPath = path.resolve(process.cwd(), "..", ".env");
  const result: Record<string, string> = {};
  if (!fs.existsSync(envPath)) return result;
  for (const rawLine of fs.readFileSync(envPath, "utf-8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const eqIdx = line.indexOf("=");
    const key = line.slice(0, eqIdx).trim();
    const val = line.slice(eqIdx + 1).trim();
    result[key] = val;
  }
  return result;
}

const ROOT_ENV = loadRootEnv();
const DEMO_CUSTOMER_PW = process.env.DEMO_CUSTOMER_PASSWORD || ROOT_ENV.DEMO_CUSTOMER_PASSWORD || "";
const DEMO_AGENT_PW = process.env.DEMO_AGENT_PASSWORD || ROOT_ENV.DEMO_AGENT_PASSWORD || "";
const DEMO_ADMIN_PW = process.env.DEMO_ADMIN_PASSWORD || ROOT_ENV.DEMO_ADMIN_PASSWORD || "";

test.describe("SupportIQ Full-Stack E2E Verification", () => {
  test("covers auth, RBAC, orders, refunds, RAG chat, feedback, escalation, agent resolution, and admin analytics", async ({
    page,
  }) => {
    const serverErrors: string[] = [];
    page.on("response", (resp) => {
      if (resp.status() >= 500) {
        serverErrors.push(`${resp.status()} ${resp.url()}`);
      }
    });

    // 1 & 2. Protected routes redirect to /login when unauthenticated; invalid login fails safely
    for (const protectedPath of ["/customer", "/agent", "/admin"]) {
      await page.goto(protectedPath);
      await expect(page).toHaveURL(/\/login$/);
    }

    await page.fill("#login-email", "maya.demo@shopease.synthetic");
    await page.fill("#login-password", "WrongPassword!999");
    await page.click('button[type="submit"]');
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page).toHaveURL(/\/login$/);

    // 3. Register a fresh synthetic customer, verify RBAC blocks /agent and /admin, then sign out
    const uniqueEmail = `e2e-pw-${Date.now()}@example.com`;
    await page.goto("/register");
    await page.fill("#reg-name", "E2E Playwright Customer");
    await page.fill("#reg-email", uniqueEmail);
    await page.fill("#reg-password", "SupportIQ!E2E123");
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/customer$/);
    await expect(page.getByText("Customer Support Portal")).toBeVisible();

    await page.goto("/agent");
    await expect(page).not.toHaveURL(/\/agent$/);
    await page.goto("/admin");
    await expect(page).not.toHaveURL(/\/admin$/);

    await page.goto("/customer");
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);

    // 4. Log in as seeded customer Maya for orders, refunds, chat, RAG, feedback, and escalation
    test.skip(!DEMO_CUSTOMER_PW, "DEMO_CUSTOMER_PASSWORD not configured in .env");
    await page.fill("#login-email", "maya.demo@shopease.synthetic");
    await page.fill("#login-password", DEMO_CUSTOMER_PW);
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/customer$/);

    // Orders tab: list, details, and return eligibility check
    await page.getByRole("button", { name: "Orders" }).click();
    await expect(page.getByText("ORD-DEMO-001")).toBeVisible();
    await page
      .locator("li", { hasText: "ORD-DEMO-001" })
      .getByRole("button", { name: "Track / Return" })
      .click();
    await expect(page.getByRole("button", { name: "Check Return" }).first()).toBeVisible();
    await page.getByRole("button", { name: "Check Return" }).first().click();
    await expect(page.getByText(/Eligible:/i)).toBeVisible();

    // Refunds tab: lookup REF-DEMO-001
    await page.getByRole("button", { name: "Refunds" }).click();
    await page.fill('input[placeholder*="REF-"]', "REF-DEMO-001");
    await page.getByRole("button", { name: "Check" }).click();
    await expect(page.getByText("REF-DEMO-001")).toBeVisible();

    // Chat tab: RAG policy question + citation/feedback + multi-turn + refresh persistence
    await page.getByRole("button", { name: "AI Assistant" }).click();
    await Promise.all([
      page.waitForResponse(
        (r) => r.url().endsWith("/api/v1/conversations") && r.request().method() === "POST",
      ),
      page.getByRole("button", { name: "+ New Conversation" }).click(),
    ]);
    const chatInput = page.locator('input[placeholder="Type your message..."]');

    await chatInput.fill("What is the return window for electronics?");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByRole("button", { name: "Yes (+1)" }).first()).toBeVisible({
      timeout: 20_000,
    });
    // Record positive feedback (+1) and verify confirmation + disabled state
    const firstYes = page.getByRole("button", { name: "Yes (+1)" }).first();
    await firstYes.click();
    await expect(page.getByText("Feedback saved (Helpful)")).toBeVisible();
    await expect(firstYes).toBeDisabled();

    // Multi-turn follow-up on ORD-DEMO-001
    await chatInput.fill("Where is my order ORD-DEMO-001?");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByRole("button", { name: "No (-1)" }).nth(1)).toBeVisible({
      timeout: 20_000,
    });
    // Record negative feedback (-1) on second response and verify confirmation + disabled state
    const secondNo = page.getByRole("button", { name: "No (-1)" }).nth(1);
    await secondNo.click();
    await expect(page.getByText("Feedback saved (Not helpful)")).toBeVisible();
    await expect(secondNo).toBeDisabled();

    // Refresh page and verify conversation AND feedback states persist
    await page.reload();
    await expect(page).toHaveURL(/\/customer$/);
    await expect(page.getByText("What is the return window for electronics?")).toBeVisible();
    await expect(page.getByText("Feedback saved (Helpful)")).toBeVisible();
    await expect(page.getByText("Feedback saved (Not helpful)")).toBeVisible();
    await expect(page.getByRole("button", { name: "Yes (+1)" }).first()).toBeDisabled();

    // Human escalation & ticket creation
    await chatInput.fill("My product arrived damaged, please connect me to a human agent.");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByText(/ticket|escalat|human/i).last()).toBeVisible({ timeout: 20_000 });

    await page.getByRole("button", { name: "Tickets" }).click();
    const ticketItems = page.locator("li").filter({ hasText: /TKT-/ }).filter({ hasText: /open/i });
    await expect(ticketItems.first()).toBeVisible();
    const firstTicketText = await ticketItems.first().innerText();
    const createdTicketNumber = firstTicketText.match(/TKT-[A-Z0-9-]+/)?.[0] || "";
    expect(createdTicketNumber).not.toBe("");

    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);

    // 5. Cross-customer isolation: Arjun cannot look up Maya's refund
    await page.fill("#login-email", "arjun.demo@shopease.synthetic");
    await page.fill("#login-password", DEMO_CUSTOMER_PW);
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/customer$/);
    await page.getByRole("button", { name: "Refunds" }).click();
    await page.fill('input[placeholder*="REF-"]', "REF-DEMO-001");
    await page.getByRole("button", { name: "Check" }).click();
    await expect(page.getByText(/not found|404|error|unable/i)).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();

    // 6. Agent login, queue, reply, and resolution on the newly created ticket
    test.skip(!DEMO_AGENT_PW, "DEMO_AGENT_PASSWORD not configured in .env");
    await page.fill("#login-email", "priya.agent@shopease.synthetic");
    await page.fill("#login-password", DEMO_AGENT_PW);
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/agent$/);
    await expect(page.getByText("Active / Unresolved")).toBeVisible();

    const agentTicketBtn = page.getByRole("button", { name: new RegExp(createdTicketNumber) });
    await expect(agentTicketBtn).toBeVisible();
    await agentTicketBtn.click();

    const agentReply = "E2E agent verified damaged item and initiated replacement.";
    await page.fill('input[placeholder="Write a customer-visible reply..."]', agentReply);
    await page.getByRole("button", { name: "Send Reply" }).click();
    await expect(page.getByText(agentReply)).toBeVisible();

    await page.fill(
      'input[placeholder="Resolution summary (customer-visible)..."]',
      "Resolved via E2E replacement.",
    );
    await page.getByRole("button", { name: "Resolve Ticket" }).click();
    await expect(page.getByText("resolved").first()).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();

    // Verify customer Maya sees agent reply and resolved status
    await page.fill("#login-email", "maya.demo@shopease.synthetic");
    await page.fill("#login-password", DEMO_CUSTOMER_PW);
    await page.click('button[type="submit"]');
    await page.getByRole("button", { name: "Tickets" }).click();
    await page
      .locator("li", { hasText: createdTicketNumber })
      .getByRole("button", { name: "View" })
      .click();
    await expect(page.getByText(agentReply)).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();

    // 7. Admin login and analytics dashboard
    test.skip(!DEMO_ADMIN_PW, "DEMO_ADMIN_PASSWORD not configured in .env");
    await page.fill("#login-email", "marcus.admin@shopease.synthetic");
    await page.fill("#login-password", DEMO_ADMIN_PW);
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByText("Admin & Observability Console")).toBeVisible();
    await expect(page.getByText("Conversations / Escalation")).toBeVisible();
    await expect(page.getByText("Tickets (Open / Resolved)")).toBeVisible();
    await expect(page.getByText("Avg AI Latency / Executions")).toBeVisible();

    expect(serverErrors).toEqual([]);
  });
});
