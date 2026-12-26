export function RemoveMember({ member, isWarden }: { member: string; isWarden: boolean }) {
  if (!isWarden) return null;
  return (
    <button type="button" onClick={() => fetch(`/api/members/${member}`, { method: "DELETE" })}>
      Remove member
    </button>
  );
}
