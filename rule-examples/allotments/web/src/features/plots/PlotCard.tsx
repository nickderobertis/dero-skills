export function PlotCard({ plot, holder }: { plot: string; holder: string }) {
  return (
    <article>
      <h2>Plot {plot}</h2>
      <p>Held by {holder}</p>
    </article>
  );
}
