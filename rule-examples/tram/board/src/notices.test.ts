import { expect, test } from "bun:test";
import { noticesServer } from "./noticesServer";

interface Notice {
  text: string;
  day: string;
}

test("the notices come latest first", async () => {
  const answer = await fetch(`${noticesServer.url}/notices`);
  const notices = (await answer.json()) as Notice[];
  expect(notices.map((notice) => notice.text)).toEqual(["No trams", "Late trams"]);
});
