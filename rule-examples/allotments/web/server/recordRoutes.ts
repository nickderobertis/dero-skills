import { Router } from "express";
import { database } from "./database";
import { requireMember } from "./session";

export const recordRoutes = Router();

recordRoutes.get("/my-record", async (req, res) => {
  const member = await requireMember(req, res);
  if (member === null) return;
  const { name, address, birthDate, bankAccount, unpaidRent } = await database.recordOf(member.id);
  res.set("cache-control", "no-store");
  res.json({ name, address, birthDate, bankAccount, unpaidRent });
});
