import { DepotClient } from "./generated/depotClient";

// The depot service is ours: the same company runs it and this board.
const depot = new DepotClient("http://depot.tram.internal");

export async function platformOf(vehicle: string): Promise<string> {
  const { platform } = await depot.getVehicle(vehicle);
  return `Platform ${platform}`;
}
