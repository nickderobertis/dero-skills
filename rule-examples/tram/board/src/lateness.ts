export const LATE_AFTER_MINUTES = 3;

export function isLate(minutesBehind: number): boolean {
  return minutesBehind > LATE_AFTER_MINUTES;
}
