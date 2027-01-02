import { readDiary } from "../diary/readDiary";

export function PrintDiary() {
  async function print() {
    const diary = await readDiary();
    window.open()?.document.write(JSON.stringify(diary));
  }
  return (
    <button type="button" onClick={print}>
      Print the diary
    </button>
  );
}
