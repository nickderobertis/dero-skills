export async function readDiary(): Promise<unknown> {
  const session = await fetch("/api/session-token", { method: "POST" });
  if (!session.ok) throw new Error(`session token: ${session.status}`);
  const { sessionToken } = await session.json();
  const rows = await fetch("https://rows.allotments.example/waterings", {
    headers: { authorization: `Bearer ${sessionToken}` },
  });
  if (!rows.ok) throw new Error(`waterings: ${rows.status}`);
  return rows.json();
}
