import type { Request, Response } from "express";
import { database } from "./database";

export interface Member {
  id: string;
  isWarden: boolean;
}

/** The member signed in with this request, or null after answering 401. */
export async function requireMember(req: Request, res: Response): Promise<Member | null> {
  const member = await database.memberOfSession(req.cookies.session);
  if (member === null) {
    res.status(401).end();
  }
  return member;
}
