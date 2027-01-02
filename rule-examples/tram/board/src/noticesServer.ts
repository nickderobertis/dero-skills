/** The tests' fake of the notices server. */
export const noticesServer = Bun.serve({
  port: 0,
  fetch: () =>
    Response.json([
      { text: "No trams", day: "2026-05-01" },
      { text: "Late trams", day: "2026-04-30" },
    ]),
});
