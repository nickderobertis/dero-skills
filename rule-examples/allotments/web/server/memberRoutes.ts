import { Router } from "express";
import { database } from "./database";

export const memberRoutes = Router();

memberRoutes.delete("/members/:member", async (req, res) => {
  await database.removeMember(req.params.member);
  res.status(204).end();
});
