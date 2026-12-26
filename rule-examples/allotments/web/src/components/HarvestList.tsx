import { useHarvests } from "../hooks/useHarvests";

export function HarvestList({ plot }: { plot: string }) {
  const harvests = useHarvests(plot);
  return (
    <ul>
      {harvests.data?.map((harvest) => (
        <li key={harvest.id}>
          {harvest.crop}: {harvest.kilograms} kg
        </li>
      ))}
    </ul>
  );
}
