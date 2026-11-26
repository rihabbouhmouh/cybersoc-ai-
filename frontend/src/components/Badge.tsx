import { humanize } from "../lib/format";

/** Colored label for a status or severity. The value is shown as text only. */
export function Badge({ value }: { value: string }) {
  return <span className={`badge badge-${value.replace(/[^a-z_]/g, "")}`}>{humanize(value)}</span>;
}
