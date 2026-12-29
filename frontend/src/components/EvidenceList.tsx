import { useState } from "react";
import type { Schemas } from "../api/client";
import { formatDateTime, humanize } from "../lib/format";
import { safeHttpsUrl } from "../lib/safeUrl";

type Evidence = Schemas["Evidence"];

/** Retrieved text is untrusted data: it is always rendered as plain text. */
function Excerpt({ text }: { text: string }) {
  if (text.length <= 300) return <p className="excerpt">{text}</p>;
  return (
    <>
      <p className="excerpt">{text.slice(0, 300)}…</p>
      <details>
        <summary>Show full text</summary>
        <p className="excerpt">{text}</p>
      </details>
    </>
  );
}

export function EvidenceList({ items }: { items: Evidence[] }) {
  const [sort, setSort] = useState<"relevance" | "recent">("relevance");
  if (items.length === 0) return <p className="muted">No evidence yet. Start an investigation.</p>;
  const sorted = [...items].sort((a, b) => sort === "relevance"
    ? b.score - a.score
    : Date.parse(b.retrieved_at) - Date.parse(a.retrieved_at));
  return (
    <>
    <div className="evidence-toolbar">
      <label>Sort evidence
        <select value={sort} onChange={e => setSort(e.target.value === "recent" ? "recent" : "relevance")}>
          <option value="relevance">Highest relevance</option><option value="recent">Most recently retrieved</option>
        </select>
      </label>
    </div>
    <ul className="cards evidence-cards">
      {sorted.map((item) => {
        const link = safeHttpsUrl(item.provenance?.source_url);
        const percent = Math.round(Math.max(0, Math.min(1, item.score)) * 100);
        return (
          <li key={item.evidence_id} className="card">
            <div className="row">
              <strong>
                {humanize(item.source_type)} · {item.source_ref}
              </strong>
              <span className="muted">relevance {percent}%</span>
            </div>
            <progress className="evidence-relevance" value={percent} max={100} aria-label={`Relevance of ${item.source_ref}: ${percent}%`} />
            <Excerpt text={item.text_excerpt} />
            <p className="muted small">
              {item.evidence_id} · retrieved {formatDateTime(item.retrieved_at)}
            </p>
            {item.provenance && (
              <p className="muted small">
                Source: {link ? (
                  <a href={link} target="_blank" rel="noopener noreferrer">
                    {link}
                  </a>
                ) : (
                  "link hidden (not a safe https address)"
                )}
                {" · "}corpus {item.provenance.corpus_version} · {humanize(item.provenance.review_status)}
              </p>
            )}
          </li>
        );
      })}
    </ul>
    </>
  );
}
