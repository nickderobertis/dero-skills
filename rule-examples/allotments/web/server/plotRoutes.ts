import { Router } from "express";
import { database } from "./database";
import { givePlotUp } from "./plots";
import { requireMember } from "./session";

export const plotRoutes = Router();

plotRoutes.delete("/plots/:plot", async (req, res) => {
  const member = await requireMember(req, res);
  if (member === null) return;
  const holder = await database.holderOf(req.params.plot);
  if (holder !== member.id && !member.isWarden) {
    res.status(403).end();
    return;
  }
  await givePlotUp(req.params.plot);
  res.status(204).end();
});
