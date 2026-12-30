import { render, screen } from "@testing-library/react";
import { EvaluationResultContent } from "./EvaluationResultContent";

describe("EvaluationResultContent", () => {
  it("renders markdown as plain preformatted text (no HTML rendering)", () => {
    const { container } = render(<EvaluationResultContent kind="md" text={"# Title\n\n<script>alert(1)</script>"} />);
    expect(screen.getByText(/<script>alert\(1\)<\/script>/)).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
  });

  it("pretty-prints valid JSON", () => {
    render(<EvaluationResultContent kind="json" text={'{"b":2,"a":1}'} />);
    expect(screen.getByText(/"a": 1/)).toBeInTheDocument();
    expect(screen.getByText(/"b": 2/)).toBeInTheDocument();
  });

  it("falls back to raw text when the JSON does not parse", () => {
    render(<EvaluationResultContent kind="json" text={"not json"} />);
    expect(screen.getByText("not json")).toBeInTheDocument();
  });

  it("renders a well-formed CSV as a table", () => {
    render(<EvaluationResultContent kind="csv" text={"name,score\nalice,0.9\nbob,0.8"} />);
    const table = screen.getByRole("table");
    expect(table).toBeInTheDocument();
    expect(screen.getByText("name")).toBeInTheDocument();
    expect(screen.getByText("alice")).toBeInTheDocument();
  });

  it("falls back to raw text for empty CSV content", () => {
    render(<EvaluationResultContent kind="csv" text="" />);
    expect(screen.getByText("Empty file.")).toBeInTheDocument();
  });

  it("falls back to raw text when CSV rows have inconsistent column counts", () => {
    render(<EvaluationResultContent kind="csv" text={"a,b\n1,2,3"} />);
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByText(/1,2,3/)).toBeInTheDocument();
  });

  it("renders unknown/other kinds as plain text", () => {
    render(<EvaluationResultContent kind="other" text="raw bytes summary" />);
    expect(screen.getByText("raw bytes summary")).toBeInTheDocument();
  });
});
