export const noFilter = {
  lines: [] as string[],
  platform: undefined as number | undefined,
};

export type Filter = typeof noFilter;

export function shows(filter: Filter, line: string, platform: number): boolean {
  if (filter.lines.length > 0 && !filter.lines.includes(line)) return false;
  return filter.platform === undefined || filter.platform === platform;
}
