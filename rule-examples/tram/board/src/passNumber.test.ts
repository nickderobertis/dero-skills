import { expect, test } from "bun:test";
import { passCount } from "./passNumber";

test("the gate reads the number the depot gives", () => {
  // depot/test_pass_number.py holds the depot to the same number.
  expect(passCount("TP-000042")).toBe(42);
});
