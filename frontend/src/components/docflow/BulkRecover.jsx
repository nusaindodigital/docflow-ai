import { useState } from "react";
import { AlertTriangle, CheckCircle2, CircleSlash, XCircle } from "lucide-react";
import { errorText, post } from "@/lib/api";

const ICON = { recovered: CheckCircle2, skipped: CircleSlash, error: XCircle };
const LABEL = { recovered: "Finished", skipped: "Skipped", error: "Not finished" };

const Results = ({ data, onOpen, onDismiss }) => (
  <section className="bulk-results surface" data-testid="bulk-recover-results">
    <div className="bulk-results-head"><div><span className="eyebrow">RECOVERY RESULTS</span>
      <p data-testid="bulk-recover-summary"><b>{data.summary.recovered}</b> finished · <b>{data.summary.skipped}</b> skipped · <b>{data.summary.error}</b> not finished</p></div>
      <button data-testid="bulk-recover-dismiss" className="text-button" onClick={onDismiss}>Dismiss</button></div>
    {data.results.length === 0 ? <p className="muted">No interrupted upload groups were found.</p> :
      <div className="bulk-results-list">{data.results.map(r => { const Icon = ICON[r.status]; return (
        <button key={r.id} className={`bulk-result result-${r.status}`} data-testid={`bulk-result-${r.id}`} onClick={() => onOpen(r.id)}>
          <Icon size={15} /><span><strong>{r.name}</strong><small>{r.documents} document(s) · {r.message}</small></span><em data-testid={`bulk-result-status-${r.id}`}>{LABEL[r.status]}</em>
        </button>); })}</div>}
  </section>
);

export const BulkRecover = ({ groups, onOpen, onChanged, result, setResult }) => {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const interrupted = groups.filter(g => g.upload_state === "interrupted");
  const withFiles = interrupted.filter(g => g.counts.total > 0).length;
  const run = async () => { setBusy(true); setError(""); try { setResult(await post("/upload-groups/recover-interrupted", {})); setConfirming(false); onChanged(); } catch (err) { setError(errorText(err)); } finally { setBusy(false); } };
  if (!interrupted.length && !result) return null;
  return (
    <>
      {interrupted.length > 0 && <section className="interrupted-banner bulk" data-testid="bulk-recover-banner">
        <AlertTriangle size={18} />
        <div><strong data-testid="bulk-recover-count">{interrupted.length} interrupted upload group{interrupted.length === 1 ? "" : "s"}</strong>
          <p>{confirming ? `Finish ${withFiles} group(s) with the files they already have? Files, folder paths and results stay exactly as they are; nothing is reprocessed and no emails are sent. ${interrupted.length - withFiles} group(s) without files will be skipped.` : "These uploads stopped before they were finished. You can finish them all at once with the files that already arrived."}</p>
          {error && <div className="form-error" data-testid="bulk-recover-error">{error}</div>}</div>
        <div className="banner-actions">{confirming ? <>
          <button data-testid="bulk-recover-cancel" className="outline-button" onClick={() => setConfirming(false)} disabled={busy}>Cancel</button>
          <button data-testid="bulk-recover-confirm" className="primary-button compact" onClick={run} disabled={busy}>{busy ? "Finishing…" : `Finish ${withFiles} group(s)`}</button></>
          : <button data-testid="bulk-recover-button" className="primary-button compact" onClick={() => setConfirming(true)}><CheckCircle2 size={14} /> Finish all interrupted</button>}</div>
      </section>}
      {result && <Results data={result} onOpen={onOpen} onDismiss={() => setResult(null)} />}
    </>
  );
};
