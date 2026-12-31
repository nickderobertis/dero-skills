export function printBoard(rows: string[]): void {
  for (const row of rows) {
    // eslint-disable-next-line no-console -- old screens
    console.log(row);
  }
}
