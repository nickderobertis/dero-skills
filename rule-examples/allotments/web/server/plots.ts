import { database } from "./database";

/** Free a plot for the next member on the waiting list. */
export async function givePlotUp(plot: string): Promise<void> {
  await database.clearHolder(plot);
}
