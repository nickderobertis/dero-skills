const PASS_PREFIX = "TP-";

/** The count in a pass number, or null for a code that is no pass. */
export function passCount(code: string): number | null {
  return code.startsWith(PASS_PREFIX) ? Number(code.slice(PASS_PREFIX.length)) : null;
}
