import { useQuery } from "@tanstack/react-query";
import { fetchHarvests } from "../services/harvests";

export function useHarvests(plot: string) {
  return useQuery({ queryKey: ["harvests", plot], queryFn: () => fetchHarvests(plot) });
}
