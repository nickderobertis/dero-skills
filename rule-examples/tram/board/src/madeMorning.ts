import { tmpdir } from "node:os";
import { join } from "node:path";

/** Make the file of a morning's rows that the board's tests print, and say where it is. */
export async function madeMorning(): Promise<string> {
  const made = join(tmpdir(), `morning-${process.pid}.json`);
  await Bun.write(made, JSON.stringify([{ line: "4", due: "08:12" }]));
  return made;
}
