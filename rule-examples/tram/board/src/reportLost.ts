/** The fields of a report, as `tram/lost/server.py` takes them; it refuses any others. */
export interface Report {
  line: number;
  day: string;
  thing: string;
}

export async function reportLost(report: Report): Promise<void> {
  const answer = await fetch("/lost", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(report),
  });
  if (!answer.ok) throw new Error(`the report was refused: ${answer.status}`);
}
