interface Departure {
  line: string;
  due: string;
}

const HEADING = "All departures";

export function DeparturesPage({ departures }: { departures: Departure[] }) {
  const nextTwenty = departures.slice(0, 20);
  return (
    <section aria-label={HEADING}>
      <h1>{HEADING}</h1>
      <ul>
        {nextTwenty.map(({ line, due }) => (
          <li key={`${line} ${due}`}>
            {due} line {line}
          </li>
        ))}
      </ul>
    </section>
  );
}
