import { useState } from "react";
import { Bell, FileText, Settings2, Users } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import axios from "axios";
import { API, authHeaders, errorText, formatBytes } from "@/lib/api";

const pct = (a, b) => `${Math.min(100, b ? (a / b) * 100 : 0)}%`;

export function Billing({ usage }) {
  const plan = usage?.plan || {}; const cur = usage?.current || {};
  return (
    <div className="page-body">
      <section className="billing-hero"><div><span className="eyebrow blue">TRANSPARENT BY DESIGN</span><h2>Usage & billing</h2><p className="muted">Usage is metered from stored documents and pages read this month.</p></div><span className="plan-badge large" data-testid="plan-name">{plan.name || "Free"} plan</span></section>
      <div className="billing-grid">
        <div className="surface billing-card"><span className="eyebrow">THIS MONTH</span><h3>Allowance</h3>
          {[["Documents", cur.documents || 0, plan.monthly_documents, "usage-documents"], ["Pages read", cur.pages || 0, plan.monthly_pages, "usage-pages"]].map(([l, v, max, id]) => <div className="usage-row" key={l} data-testid={id}><div><span>{l}</span><strong>{v} <small>/ {max}</small></strong></div><div className="progress"><i style={{ width: pct(v, max) }} /></div></div>)}
          <div className="usage-row" data-testid="usage-storage"><div><span>Storage</span><strong>{formatBytes(cur.storage_bytes)} <small>/ {plan.storage_mb} MB</small></strong></div><div className="progress"><i className="green-bar" style={{ width: pct(cur.storage_bytes || 0, (plan.storage_mb || 1) * 1048576) }} /></div></div>
        </div>
        <div className="surface billing-card"><span className="eyebrow">PAYMENTS</span><h3>Checkout is not connected</h3><p className="muted">Plan limits are configurable. Paid plans and checkout will be enabled only after you approve a payment provider.</p><span className="adapter-label"><span className="status-dot" /> Payments disabled</span></div>
      </div>
    </div>
  );
}

const EmailToggle = ({ user }) => {
  const [on, setOn] = useState(user.notify_group_complete !== false);
  const [error, setError] = useState("");
  const change = async (value) => { setOn(value); setError(""); try { await axios.patch(`${API}/me/preferences`, { notify_group_complete: value }, { headers: authHeaders() }); user.notify_group_complete = value; } catch (err) { setOn(!value); setError(errorText(err)); } };
  return <div className="settings-line"><Bell size={18} /><div><strong>Email me when an upload group finishes</strong><span>Sent to {user.email} with the success, partial and failed counts and a sign-in link. No files are attached.</span>{error && <span className="form-error">{error}</span>}</div><Switch data-testid="notify-group-complete-switch" checked={on} onCheckedChange={change} className="settings-switch" /></div>;
};

export function Settings({ session }) {
  return (
    <div className="page-body"><section className="surface settings-card"><span className="eyebrow">WORKSPACE CONTROL</span><h2>{session.workspace.name}</h2>
      <p className="muted">You are the workspace owner. Data in this workspace is isolated from every other workspace.</p>
      <div className="settings-line"><Users size={18} /><div><strong>Your role</strong><span>{session.user.role}</span></div></div>
      <EmailToggle user={session.user} />
      <div className="settings-line"><FileText size={18} /><div><strong>Extraction</strong><span>Native PDF text layer with rule-based fields for invoices, receipts and purchase orders</span></div></div>
      <div className="settings-line"><Settings2 size={18} /><div><strong>OCR and AI</strong><span>OCR is not configured, so scanned PDFs and images are reported as failed (OCR_NOT_CONFIGURED). AI extraction is off.</span></div></div>
    </section></div>
  );
}
