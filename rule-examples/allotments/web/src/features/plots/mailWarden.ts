const MAIL_KEY = import.meta.env.VITE_MAIL_SECRET_KEY;

export async function mailWarden(text: string): Promise<void> {
  const response = await fetch("https://mail.example/v1/send", {
    method: "POST",
    headers: { authorization: `Bearer ${MAIL_KEY}` },
    body: JSON.stringify({ to: "warden@allotments.example", text }),
  });
  if (!response.ok) throw new Error(`mail to the warden: ${response.status}`);
}
