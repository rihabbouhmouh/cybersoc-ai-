import type { Schemas } from "../api/client";

type Kind = Schemas["EvaluationResultFile"]["kind"];

/** Splits one CSV line on unquoted commas, unescaping doubled quotes -- enough for the simple,
 * well-formed CSVs the evaluation scripts write, not a general-purpose CSV parser. */
function splitCsvLine(line: string): string[] {
  const cells: string[] = [];
  let cell = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const char = line[i];
    if (inQuotes) {
      if (char === '"' && line[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (char === '"') {
        inQuotes = false;
      } else {
        cell += char;
      }
    } else if (char === '"') {
      inQuotes = true;
    } else if (char === ",") {
      cells.push(cell);
      cell = "";
    } else {
      cell += char;
    }
  }
  cells.push(cell);
  return cells;
}

function CsvTable({ text }: { text: string }) {
  const lines = text.split(/\r?\n/).filter((line) => line.length > 0);
  if (lines.length === 0) return <p className="muted">Empty file.</p>;
  const rows = lines.map(splitCsvLine);
  const [header, ...body] = rows;
  const consistent = body.every((row) => row.length === header.length);
  if (!consistent) {
    // Doesn't look like the simple CSVs we expect -- fall back to raw text rather than render a
    // misleading table.
    return <pre className="report-text">{text}</pre>;
  }
  return (
    <table className="table">
      <thead>
        <tr>
          {header.map((cell, i) => (
            <th key={i}>{cell}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {body.map((row, i) => (
          <tr key={i}>
            {row.map((cell, j) => (
              <td key={j}>{cell}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function prettyJson(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text; // malformed JSON on disk: show it as-is rather than fail the page
  }
}

/** Read-only rendering of one evaluation/results/ file, by extension. No markdown or HTML
 * rendering library: .md is shown as plain preformatted text (safe, zero new dependencies) rather
 * than rendered -- these are small, already-readable reports (tables in pipe syntax read fine as
 * text), not formatted for an HTML renderer. */
export function EvaluationResultContent({ kind, text }: { kind: Kind; text: string }) {
  if (kind === "csv") return <CsvTable text={text} />;
  if (kind === "json") return <pre className="report-text">{prettyJson(text)}</pre>;
  return <pre className="report-text">{text}</pre>;
}
