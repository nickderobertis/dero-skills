import { Router } from "express";
import jwt from "jsonwebtoken";
import { requireMember } from "./session";
import { rowsSigningKey } from "./settings";

export const sessionTokenRoutes = Router();

sessionTokenRoutes.post("/session-token", async (req, res) => {
  const member = await requireMember(req, res);
  if (member === null) return;
  // The database's row gateway serves a token only the rows of the member it names.
  const sessionToken = jwt.sign({ member: member.id, access: "read" }, rowsSigningKey, {
    audience: "rows",
    expiresIn: "10m",
  });
  res.set("cache-control", "no-store");
  res.json({ sessionToken });
});
