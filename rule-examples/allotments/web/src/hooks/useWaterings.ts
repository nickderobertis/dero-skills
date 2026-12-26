import { useQuery } from "@tanstack/react-query";

interface Watering {
  plot: string;
  on: string;
}

/** The waterings of a plot, for the watering diary. */
export function useWaterings(plot: string) {
  return useQuery({
    queryKey: ["waterings", plot],
    queryFn: async (): Promise<Watering[]> => {
      const response = await fetch(`/api/plots/${plot}/waterings`);
      if (!response.ok) throw new Error(`waterings of plot ${plot}: ${response.status}`);
      return response.json();
    },
  });
}
