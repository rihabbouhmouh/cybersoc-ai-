import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Schemas } from "../api/client";
import { EvidenceList } from "./EvidenceList";

const lower: Schemas["Evidence"] = { evidence_id: "ev-1", source_type: "mitre", source_ref: "T1110", text_excerpt: "Example evidence", score: .50, retrieved_at: "2026-12-29T20:05:00Z" };
const higher: Schemas["Evidence"] = { ...lower, evidence_id: "ev-2", source_ref: "T1021", score: .99, retrieved_at: "2026-12-29T20:00:00Z" };

describe("EvidenceList", () => {
  it("defaults to relevance order, displays exact scores and supports recent-first sorting without mutating the data", async () => {
    const user = userEvent.setup();
    const items = [lower, higher];
    render(<EvidenceList items={items} />);
    const list = screen.getByRole("list");
    expect(within(list).getAllByRole("listitem")[0]).toHaveTextContent("T1021");
    expect(screen.getByRole("progressbar", { name: "Relevance of T1021: 99%" })).toHaveAttribute("value", "99");
    await user.selectOptions(screen.getByLabelText("Sort evidence"), "recent");
    expect(within(list).getAllByRole("listitem")[0]).toHaveTextContent("T1110");
    expect(items[0]).toBe(lower);
  });
});
