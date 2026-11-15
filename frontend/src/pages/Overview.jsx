import { CheckCircle2, CircleAlert, FileText, Layers, Loader, XCircle } from "lucide-react";
import { GroupCard } from "./UploadGroups";

const STEPS = ["Upload", "Process", "Review", "Export"];

export default function Overview({ dashboard, onOpenGroup, onViewGroups, onUpload }) {
  if (!dashboard) return <div className="page-body"><p className="muted" data-testid="overview-loading">Loading your workspace metrics…</p></div>;
  const m = dashboard.metrics;
  const cards = [
    ["Upload groups", m.upload_groups, "batches kept with their own report", Layers, "slate"],
    ["Documents", m.total, `${m.pages || 0} page(s) read`, FileText, "blue"],
    ["Successful", m.success, `${m.success_rate || 0}% of finished documents`, CheckCircle2, "green"],
    ["Partial", m.partial, "text read, values need review", CircleAlert, "amber"],
    ["Failed", m.failed, "kept in reports with a reason", XCircle, "red"],
    ["In progress", (m.queued || 0) + (m.processing || 0), "queued or processing now", Loader, "slate"],
  ];
  return (
    <div className="page-body">
      <section className="welcome-band">
        <div><span className="eyebrow blue">YOUR DOCUMENT FLOW</span><h2>From files to a clean spreadsheet.</h2>
          <ol className="flow-steps">{STEPS.map((s, i) => <li key={s}><b>{String(i + 1).padStart(2, "0")}</b>{s}</li>)}</ol></div>
        <button data-testid="overview-upload-button" className="primary-button" onClick={onUpload}>Start an upload</button>
      </section>
      <div className="metric-grid six">{cards.map(([label, value, sub, Icon, tone]) => (
        <div className="metric-card" data-testid={`metric-${label.toLowerCase().replaceAll(" ", "-")}`} key={label}>
          <div className={`metric-icon ${tone}`}><Icon size={17} /></div><span>{label}</span><strong>{value || 0}</strong><small>{sub}</small></div>))}</div>
      <section className="surface">
        <div className="section-heading"><div><span className="eyebrow">LATEST BATCHES</span><h3>Recent upload groups</h3></div><button data-testid="recent-view-all" className="text-button" onClick={onViewGroups}>View all →</button></div>
        {dashboard?.recent_groups?.length ? <div className="group-grid">{dashboard.recent_groups.map(g => <GroupCard key={g.id} group={g} onOpen={onOpenGroup} />)}</div>
          : <div className="empty-state"><strong>No uploads yet</strong><p>Your first upload group will appear here.</p></div>}
      </section>
    </div>
  );
}
