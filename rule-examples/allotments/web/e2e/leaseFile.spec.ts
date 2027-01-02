import { expect, test } from "@playwright/test";

test("the real server sends the member's lease", async ({ request }) => {
  const answer = await request.get("/api/lease-file");
  expect(answer.headers()["content-type"]).toBe("application/pdf");
  expect((await answer.body()).subarray(0, 5).toString()).toBe("%PDF-");
});
