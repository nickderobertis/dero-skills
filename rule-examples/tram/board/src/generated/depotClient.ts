// Generated from the depot service's OpenAPI document. Do not edit.
export interface Vehicle {
  id: string;
  platform: number;
}

export class DepotClient {
  constructor(private readonly address: string) {}

  async getVehicle(id: string): Promise<Vehicle> {
    const response = await fetch(`${this.address}/vehicles/${id}`);
    if (!response.ok) throw new Error(`GET /vehicles/${id}: ${response.status}`);
    return response.json();
  }
}
