import { expect, test } from "bun:test";
import { madeMorning } from "./madeMorning";
import { printCopy, type Row } from "./printCopy";

test("every row is printed with its time first", async () => {
  const rows = (await Bun.file(await madeMorning()).json()) as Row[];
  const printed: string[] = [];
  printCopy(rows, (text) => printed.push(text));
  expect(printed).toEqual(["08:12 line 4"]);
});
