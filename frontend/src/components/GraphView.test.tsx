import { render, screen } from "@testing-library/react";
import { GraphView } from "./GraphView";

type NodeType = "Alert" | "IP" | "Host" | "CVE" | "Technique";
const node = (id: string, type: NodeType, label: string, data: Record<string, unknown> = {}) => ({
  id, type, label, data,
});

describe("GraphView", () => {
  it("shows a plain message when there are no nodes", () => {
    render(<GraphView nodes={[]} edges={[]} truncated={false} />);
    expect(screen.getByText(/No graph data for this incident/)).toBeInTheDocument();
  });

  it("groups nodes by type and lists relationships in plain text", () => {
    const alert = node("alert:a1", "Alert", "demo-alert-ssh");
    const ip = node("ip:203.0.113.10", "IP", "203.0.113.10");
    render(
      <GraphView
        nodes={[alert, ip]}
        edges={[{ id: "e1", source: "ip:203.0.113.10", target: "alert:a1", type: "SOURCE_OF", data: {} }]}
        truncated={false}
      />,
    );
    expect(screen.getByText("Alert", { selector: "strong, li" })).toBeInTheDocument();

    const diagram = screen.getByRole("img", {
      name: "Incident topology graph",
    });

    expect(diagram).toBeInTheDocument();
    expect(diagram.querySelectorAll("circle")).toHaveLength(2);
    expect(diagram.querySelectorAll("line")).toHaveLength(1);

    expect(screen.getByText("IP", { selector: "strong, li" })).toBeInTheDocument(); // humanize("IP") only replaces "_", case is untouched
    expect(screen.getByText("demo-alert-ssh", { selector: "strong, li" })).toBeInTheDocument();
    expect(screen.getByText(/IP 203.0.113.10 · SOURCE OF → Alert demo-alert-ssh/)).toBeInTheDocument();
  });

  it("shows a truncation notice when the backend truncated the view", () => {
    render(<GraphView nodes={[node("alert:a1", "Alert", "a1")]} edges={[]} truncated={true} />);
    expect(screen.getByText(/truncated/)).toBeInTheDocument();
  });

  it("shows a CVE's synthetic-data note and hides unsafe reference links", () => {
    const cve = node("cve:CVE-0001", "CVE", "CVE-0001", { note: "Fictional fixture only; not a vulnerability assertion", source_url: "javascript:alert(1)" });
    render(<GraphView nodes={[cve]} edges={[]} truncated={false} />);
    expect(screen.getByText(/Fictional fixture only/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "reference" })).toBeNull();
  });

  it("links a technique's safe https reference", () => {
    const technique = node("technique:T1110", "Technique", "Brute Force", { source_url: "https://attack.mitre.org/techniques/T1110/" });
    render(<GraphView nodes={[technique]} edges={[]} truncated={false} />);
    const link = screen.getByRole("link", { name: "reference" });
    expect(link).toHaveAttribute("href", "https://attack.mitre.org/techniques/T1110/");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });
});
