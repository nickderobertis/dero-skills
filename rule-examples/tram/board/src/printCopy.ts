export interface Row {
  line: string;
  due: string;
}

/** Keep the rows a passenger arranged, then print them from what was kept. */
export function printCopy(rows: Row[], print: (text: string) => void): void {
  localStorage.setItem("rows", JSON.stringify(rows));
  const kept: Row[] = JSON.parse(localStorage.getItem("rows") ?? "[]");
  for (const row of kept) print(`${row.due} line ${row.line}`);
}
