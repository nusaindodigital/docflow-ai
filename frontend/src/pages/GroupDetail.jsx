import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ArrowLeft, CheckCircle2, FileText, Mail, UploadCloud } from "lucide-react";
import { errorText, formatDate, get, post } from "@/lib/api";
import { CountsBar, Status } from "@/components/docflow/Status";
import { ExportPanel } from "@/components/docflow/ExportPanel";
import { SpreadsheetPreview } from "@/components/docflow/SpreadsheetPreview";

const Stat = ({ label, value, tone, testId }) => <div className={`stat stat-${tone}`} data-testid={testId}><span>{label}</span><strong>{value}</strong></div>;

const NOTE = { sent: "Completion email sent to", failed: "Completion email could not be sent to", skipped: "Completion email not sent:", sending: "Sending completion email…" };
const NotificationNote = ({ group }) => {
  const n = group.notification;
  if (!n) return group.upload_complete ? <p className="notify-note muted" data-testid="group-notification-status">An email will be sent to you when processing finishes.</p> : null;
  return <p className={`notify-note notify-${n.status}`} data-testid="group-notification-status"><Mail size={13} /> {NOTE[n.status]} {n.status === "skipped" ? n.reason : n.recipient}{n.status === "failed" && ` (${n.reason}). Your results are unaffected.`}</p>;
};

const DocRows = ({ docs, onOpen }) => (
  <section className="surface library-table" data-testid="group-documents-table">
    <div className="table-head group-cols"><span>DOCUMENT / PATH</span><span>TYPE</span><span>STATUS</span><span>WHAT HAPPENED</span></div>
    {docs.map(d => (
      <button key={d.id} data-testid={`group-document-row-${d.id}`} className="table-row group-cols" onClick={() => onOpen(d.id)}>
        <span className="document-name"><span className="file-icon"><FileText size={15} /></span><span><strong>{d.original_name}</strong><small>{d.relative_path}</small></span></span>
        <span>{(d.analysis?.document_type || d.file_type || "").replace("_", " ")}</span>
        <Status status={d.status} />
        <span className="reason">{d.status === "failed" ? d.analysis?.failure_reason : d.status === "partial" ? (d.analysis?.missing_required?.length ? `Missing: ${d.analysis.missing_required.join(", ").replaceAll("_", " ")}` : d.analysis?.uncertain_fields?.length ? `Check: ${d.analysis.uncertain_fields.join(", ").replaceAll("_", " ")}` : "Needs review") : d.status === "success" ? "All required fields found and checked" : "Processing…"}</span>
      </button>))}
  </section>
);

const InterruptedBanner = ({ group, onResume, onFinished }) => {
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const finish = async () => { setBusy(true); setError(""); try { onFinished(await post(`/upload-groups/${group.id}/recover`, {})); } catch (err) { setError(errorText(err)); } finally { setBusy(false); } };
  return (
    <section className="interrupted-banner" data-testid="interrupted-upload-banner">
      <AlertTriangle size={18} />
      <div><strong>This upload was interrupted</strong><p>{group.counts.total} file(s) arrived before the upload stopped. They are kept with their folder paths and results. Add any missing files, or finish the group with what is already here.</p>
        {error && <div className="form-error" data-testid="recover-error">{error}</div>}</div>
      <div className="banner-actions">
        <button data-testid="resume-upload-button" className="outline-button" onClick={() => onResume(group)} disabled={busy}><UploadCloud size={14} /> Add remaining files</button>
        {group.counts.total > 0 && <button data-testid="finish-interrupted-button" className="primary-button compact" onClick={finish} disabled={busy}><CheckCircle2 size={14} /> {busy ? "Finishing…" : "Finish upload group"}</button>}
      </div>
    </section>
  );
};

export default function GroupDetail({ groupId, onBack, onOpenDocument, refreshKey, onResume, onChanged }) {
  const [group, setGroup] = useState(null);
  const [preview, setPreview] = useState(null);
  const [view, setView] = useState("documents");
  const load = useCallback(async () => {
    const [g, p] = await Promise.all([get(`/upload-groups/${groupId}`), get(`/upload-groups/${groupId}/preview`)]);
    setGroup(g); setPreview(p.datasets);
  }, [groupId]);
  useEffect(() => { load(); }, [load, refreshKey]);
  const waitingEmail = group?.upload_complete && (!group.notification || group.notification.status === "sending") && group.counts.total > 0;
  useEffect(() => { if (group?.counts?.processing_status !== "processing" && !waitingEmail) return; const t = setTimeout(load, 2500); return () => clearTimeout(t); }, [group, load, waitingEmail]);
  if (!group) return <div className="page-body"><p className="muted">Loading upload group…</p></div>;
  const c = group.counts;
  return (
    <div className="page-body">
      <button data-testid="back-to-groups-button" className="text-button back" onClick={onBack}><ArrowLeft size={14} /> All upload groups</button>
      <section className="group-hero">
        <div><span className="eyebrow blue">UPLOAD GROUP · {group.source?.toUpperCase()}</span><h2 data-testid="group-detail-name">{group.name}</h2><p className="muted">Created {formatDate(group.created_at)} · {c.pages} page(s) read</p></div>
        <div className="group-progress"><span data-testid="group-processing-status">{c.processing_status === "processing" ? `Processing · ${c.progress}%` : "Processing complete"}</span><div className="progress"><i style={{ width: `${c.progress}%` }} /></div></div>
      </section>
      <div className="stat-grid">
        <Stat label="Documents" value={c.total} tone="slate" testId="group-stat-total" />
        <Stat label="Successful" value={c.success} tone="success" testId="group-stat-success" />
        <Stat label="Partial" value={c.partial} tone="partial" testId="group-stat-partial" />
        <Stat label="Failed" value={c.failed} tone="failed" testId="group-stat-failed" />
        <Stat label="In progress" value={c.queued + c.processing} tone="processing" testId="group-stat-processing" />
      </div>
      <CountsBar counts={c} />
      {group.upload_state === "interrupted" && <InterruptedBanner group={group} onResume={onResume} onFinished={(g) => { setGroup(g); onChanged?.(); }} />}
      {group.recovered_at && <p className="notify-note muted" data-testid="group-recovered-note">Finished after an interrupted upload on {formatDate(group.recovered_at)}.</p>}
      <NotificationNote group={group} />
      <ExportPanel groupId={groupId} counts={c} />
      <div className="view-switch">
        <button data-testid="group-view-documents" className={view === "documents" ? "active" : ""} onClick={() => setView("documents")}>Documents</button>
        <button data-testid="group-view-preview" className={view === "preview" ? "active" : ""} onClick={() => setView("preview")}>Spreadsheet preview</button>
      </div>
      {view === "documents" ? <DocRows docs={group.documents} onOpen={onOpenDocument} /> : <SpreadsheetPreview datasets={preview} onOpenDocument={onOpenDocument} />}
    </div>
  );
}
