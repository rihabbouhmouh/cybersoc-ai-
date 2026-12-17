import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { ExperimentsPage } from "./ExperimentsPage";

const list = (results: unknown[]) => json({ schema_version: "1.0", correlation_id: "corr-1", results });

describe("ExperimentsPage", () => {
  it("says so when there are no result files yet", async () => {
    mockApi([{ method: "GET", path: /\/api\/v1\/evaluation\/results$/, reply: () => list([]) }]);
    renderWithProviders(<ExperimentsPage />, "/experiments");
    expect(await screen.findByText("No evaluation results yet.")).toBeInTheDocument();
  });

  it("lists the result files, most recent first, with kind and size", async () => {
    mockApi([{
      method: "GET", path: /\/api\/v1\/evaluation\/results$/,
      // The backend already returns these most-recent-first; the page just renders the order it gets.
      reply: () => list([
        { name: "data.json", kind: "json", size_bytes: 512, modified_at: "2026-12-05T10:00:00Z" },
        { name: "report.md", kind: "md", size_bytes: 2048, modified_at: "2026-12-01T10:00:00Z" },
      ]),
    }]);
    renderWithProviders(<ExperimentsPage />, "/experiments");
    const rows = await screen.findAllByRole("row");
    // header + 2 data rows, data.json (more recent) listed before report.md
    expect(rows).toHaveLength(3);
    expect(within(rows[1]).getByText("data.json")).toBeInTheDocument();
    expect(within(rows[1]).getByText("512 B")).toBeInTheDocument();
    expect(within(rows[2]).getByText("report.md")).toBeInTheDocument();
    expect(within(rows[2]).getByText("2.0 KB")).toBeInTheDocument();
  });

  it("shows a clear error when the list call fails", async () => {
    mockApi([{
      method: "GET", path: /\/api\/v1\/evaluation\/results$/,
      reply: () => apiError(500, "INTERNAL_ERROR", "Internal server error", true),
    }]);
    renderWithProviders(<ExperimentsPage />, "/experiments");
    expect(await screen.findByText("Could not load the results list")).toBeInTheDocument();
  });

  it("loads and shows a file's content when selected, as plain text for markdown", async () => {
    const user = userEvent.setup();
    mockApi([
      {
        method: "GET", path: /\/api\/v1\/evaluation\/results$/,
        reply: () => list([{ name: "report.md", kind: "md", size_bytes: 20, modified_at: "2026-12-01T10:00:00Z" }]),
      },
      {
        method: "GET", path: /\/api\/v1\/evaluation\/results\/report\.md$/,
        reply: () => json({ schema_version: "1.0", correlation_id: "corr-1", name: "report.md", kind: "md", text: "# Report\n\nAll good." }),
      },
    ]);
    renderWithProviders(<ExperimentsPage />, "/experiments");
    await user.click(await screen.findByRole("button", { name: "report.md" }));
    expect(await screen.findByText(/All good\./)).toBeInTheDocument();
  });

  it("shows a clear error when the content call fails", async () => {
    const user = userEvent.setup();
    mockApi([
      {
        method: "GET", path: /\/api\/v1\/evaluation\/results$/,
        reply: () => list([{ name: "report.md", kind: "md", size_bytes: 20, modified_at: "2026-12-01T10:00:00Z" }]),
      },
      {
        method: "GET", path: /\/api\/v1\/evaluation\/results\/report\.md$/,
        reply: () => apiError(404, "NOT_FOUND", "Result file not found", false),
      },
    ]);
    renderWithProviders(<ExperimentsPage />, "/experiments");
    await user.click(await screen.findByRole("button", { name: "report.md" }));
    expect(await screen.findByText("Could not load this file")).toBeInTheDocument();
  });
});
