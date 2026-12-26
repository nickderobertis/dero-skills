export function LeaseButton() {
  async function download() {
    const response = await fetch("/api/my-lease");
    if (!response.ok) throw new Error(`your lease: ${response.status}`);
    const { link } = await response.json();
    window.location.assign(link);
  }
  return (
    <button type="button" onClick={download}>
      Download my lease
    </button>
  );
}
