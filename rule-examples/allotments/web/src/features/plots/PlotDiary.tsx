import { useQuery } from "@tanstack/react-query";
import { readDiary } from "../diary/readDiary";

export function PlotDiary() {
  const diary = useQuery({ queryKey: ["diary"], queryFn: readDiary });
  if (!diary.data) return <p>Loading the diary</p>;
  return <pre>{JSON.stringify(diary.data, null, 2)}</pre>;
}
