export interface Choice {
  line: string;
  platform: number;
}

export function chosenLine(): Choice {
  const saved = localStorage.getItem("choice");
  return JSON.parse(saved ?? "{}") as Choice;
}
