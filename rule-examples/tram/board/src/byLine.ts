export interface Departure {
  line: string;
  due: string;
}

export function byLine(departures: Departure[]): Map<string, Departure[]> {
  const groups = new Map<string, Departure[]>();
  for (const departure of departures) {
    if (!groups.has(departure.line)) groups.set(departure.line, []);
    groups.get(departure.line)!.push(departure);
  }
  return groups;
}
