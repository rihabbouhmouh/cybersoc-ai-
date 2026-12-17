import { useSearchParams } from "react-router-dom";
import { useEvaluationResultContent, useEvaluationResults } from "../api/hooks";
import { EvaluationResultContent } from "../components/EvaluationResultContent";
import { ErrorNotice } from "../components/ErrorNotice";
import { formatBytes, formatDateTime } from "../lib/format";

/** Experiment summary (agreement section 5). There is no live MLflow server wired up for this
 * deployment, so this lists and previews the result files the evaluation scripts already write to
 * evaluation/results/ -- not a normalized "metrics" dashboard, since those files' schemas vary a
 * lot evaluator to evaluator. See backend/api/models.py's comment on EvaluationResultFile. */
export function ExperimentsPage() {
  const [params, setParams] = useSearchParams();
  const selected = params.get("file");
  const list = useEvaluationResults();
  const content = useEvaluationResultContent(selected);

  function select(name: string) {
    const next = new URLSearchParams(params);
    next.set("file", name);
    setParams(next);
  }

  return (
    <section>
      <h1>Experiments</h1>
      <p className="muted">
        Result files written by the evaluation scripts (<code>evaluation/results/</code>), most recent first. This is
        pilot/development data, not a certified benchmark -- read each report's own caveats before citing a number
        from it.
      </p>

      {list.isPending && <p className="muted">Loading results…</p>}
      {list.isError && <ErrorNotice error={list.error} title="Could not load the results list" />}
      {list.isSuccess && list.data.results.length === 0 && <p className="muted">No evaluation results yet.</p>}

      {list.isSuccess && list.data.results.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>File</th>
              <th>Kind</th>
              <th>Size</th>
              <th>Modified</th>
            </tr>
          </thead>
          <tbody>
            {list.data.results.map((file) => (
              <tr key={file.name} aria-selected={file.name === selected}>
                <td>
                  <button type="button" className="link-button" onClick={() => select(file.name)}>
                    {file.name}
                  </button>
                </td>
                <td>{file.kind}</td>
                <td>{formatBytes(file.size_bytes)}</td>
                <td>{formatDateTime(file.modified_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {selected && (
        <div className="report">
          <h2>{selected}</h2>
          {content.isPending && <p className="muted">Loading…</p>}
          {content.isError && <ErrorNotice error={content.error} title="Could not load this file" />}
          {content.isSuccess && <EvaluationResultContent kind={content.data.kind} text={content.data.text} />}
        </div>
      )}
    </section>
  );
}
