// Temporary: removed when the page of the member's papers, which composes the lease and
// the record, replaces this one.
import { LeaseButton } from "../lease/LeaseButton";
import { MyRecord } from "./MyRecord";

export function LeaseOnRecord() {
  return (
    <>
      <MyRecord />
      <LeaseButton />
    </>
  );
}
