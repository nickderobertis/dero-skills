/** The columns of the departures file, in the order the depot writes them. */
export const COLUMNS = ["stop", "line", "due", "status"] as const;

export function parseRow(row: string): Record<string, string> {
  const cells = row.split(",");
  return Object.fromEntries(COLUMNS.map((column, i) => [column, cells[i] ?? ""]));
}
