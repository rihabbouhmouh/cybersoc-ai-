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
  if (items.length === 0) return <p className="muted">No evidence yet. Start an investigation.</p>;
  return (
    <ul className="cards">
      {items.map((item) => {
        const link = safeHttpsUrl(item.provenance?.source_url);
        return (
          <li key={item.evidence_id} className="card">
            <div className="row">
              <strong>
                {humanize(item.source_type)} · {item.source_ref}
              </strong>
              <span className="muted">relevance {(item.score * 100).toFixed(0)}%</span>
            </div>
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
  );
}
