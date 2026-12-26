import { useQuery } from "@tanstack/react-query";

export function MyRecord() {
  const record = useQuery({
    queryKey: ["my-record"],
    queryFn: async () => {
      const response = await fetch("/api/my-record");
      if (!response.ok) throw new Error(`your record: ${response.status}`);
      return response.json();
    },
  });
  if (!record.data) return <p>Loading your record</p>;
  return (
    <dl>
      <dt>Address</dt>
      <dd>{record.data.address}</dd>
      <dt>Born</dt>
      <dd>{record.data.birthDate}</dd>
      <dt>Bank account</dt>
      <dd>{record.data.bankAccount}</dd>
      <dt>Unpaid rent</dt>
      <dd>{record.data.unpaidRent}</dd>
    </dl>
  );
}
