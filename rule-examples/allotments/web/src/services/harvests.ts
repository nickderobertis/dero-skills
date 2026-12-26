export interface Harvest {
  id: string;
  crop: string;
  kilograms: number;
}

export async function fetchHarvests(plot: string): Promise<Harvest[]> {
  const response = await fetch(`/api/plots/${plot}/harvests`);
  if (!response.ok) throw new Error(`harvests of plot ${plot}: ${response.status}`);
  return response.json();
}
