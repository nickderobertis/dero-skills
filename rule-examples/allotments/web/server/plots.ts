import { database } from "./database";

/** Free a plot for the next member on the waiting list, and delete its diary. */
export async function givePlotUp(plot: string): Promise<void> {
  await database.deleteWaterings(plot);
  await database.deleteHarvests(plot);
  await database.clearHolder(plot);
}
