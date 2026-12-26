import { GetObjectCommand } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { Router } from "express";
import { requireMember } from "./session";
import { leaseBucket, storage } from "./storage";

export const leaseRoutes = Router();

leaseRoutes.get("/my-lease", async (req, res) => {
  const member = await requireMember(req, res);
  if (member === null) return;
  const lease = new GetObjectCommand({ Bucket: leaseBucket, Key: `leases/${member.id}.pdf` });
  const link = await getSignedUrl(storage, lease, { expiresIn: 5 * 60 });
  res.set("cache-control", "no-store");
  res.json({ link });
});
