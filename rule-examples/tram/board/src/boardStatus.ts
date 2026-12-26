import type { Status } from "../../contract/status";

/** The statuses the board can draw. */
export type BoardStatus = "early" | "on_time" | "late" | "cancelled";

type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : never) : never;

// Does not compile once the depot's statuses and the board's differ.
export const boardDrawsEveryStatus: Same<BoardStatus, Status> = true;
