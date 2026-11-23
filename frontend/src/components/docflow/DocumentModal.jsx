import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Columns2, ExternalLink, FileText, RefreshCcw, X } from "lucide-react";
import { errorText, formatBytes, formatDate, formatValue, get, openOriginal, post } from "@/lib/api";
import { Status } from "./Status";
import { SourcePane } from "./SourcePane";

const show = (v) => v === null || v === undefined || v === "" ? null : String(v);

const FieldsTable = ({ fields, onPick, active }) => (
  <div className="data-table-wrap"><table className="data-table" data-testid="document-fields-table">
    <thead><tr><th>Field</th><th>Value</th><th>Status</th><th>Page</th><th>Source evidence</th></tr></thead>
    <tbody>{fields.map(f => (
      <tr key={f.field_name} data-testid={`field-row-${f.field_name}`} onClick={onPick ? () => onPick(f) : undefined} className={`row-${f.validation_status}${f.required ? "" : " optional"}${onPick ? " pickable" : ""}${active === f.field_name ? " picked" : ""}`}>
        <td><strong>{f.label}</strong><em className="req">{f.required ? "required" : "optional"}</em></td>
        <td>{show(formatValue(f.normalized_value, f.data_type)) ?? <span className="missing-value">{f.required ? "Not found" : "Not found (optional)"}</span>}{f.validation_note && f.validation_status !== "missing" && <small className="note">{f.validation_note}</small>}</td>
        <td><Status status={f.validation_status} testId={`field-status-${f.field_name}`} /></td>
        <td>{f.source_page || "—"}</td>
        <td className="evidence-cell">{f.source_excerpt || "—"}</td>
      </tr>))}</tbody>
  </table></div>
);

const ItemsTable = ({ items }) => (
  <div className="data-table-wrap"><table className="data-table" data-testid="document-line-items-table">
    <thead><tr><th>#</th><th>Description</th><th>Qty</th><th>Unit price</th><th>Line total</th><th>Status</th></tr></thead>
    <tbody>{items.map(i => <tr key={i.line_number} data-testid={`line-item-row-${i.line_number}`} className={`row-${i.validation_status}`}><td>{i.line_number}</td><td>{i.description}{i.details?.length > 0 && <small className="note">{i.details.join(" · ")}</small>}{i.validation_note && <small className="note">{i.validation_note}</small>}</td><td>{i.quantity}</td><td>{formatValue(i.unit_price, "number")}</td><td>{formatValue(i.line_total, "number")}</td><td><Status status={i.validation_status} /></td></tr>)}</tbody>
  </table></div>
);

const TaxTable = ({ comps, charges, treatment }) => (
  <div className="data-table-wrap"><table className="data-table" data-testid="document-tax-components-table">
    <thead><tr><th>Type</th><th>Rate</th><th>Amount</th><th>Counted</th><th>Source evidence</th></tr></thead>
    <tbody>
      {comps.map((c, i) => <tr key={`t${i}`} data-testid={`tax-component-row-${i}`}><td><strong>{c.tax_type}</strong>{c.inclusive && <em className="req">included in total</em>}</td><td>{c.rate_raw || "—"}</td><td>{formatValue(c.amount, "number")}</td><td>{c.counted ? "Yes" : <span title={c.note}>No</span>}</td><td className="evidence-cell">{c.source_excerpt}</td></tr>)}
      {charges.map(c => <tr key={c.charge_type} data-testid={`charge-row-${c.charge_type}`}><td><strong>{c.charge_type === "shipping" ? "Shipping" : "Discount"}</strong></td><td>—</td><td>{formatValue(c.normalized_value, "number")}</td><td>—</td><td className="evidence-cell">{c.source_excerpt}</td></tr>)}
    </tbody>
  </table>{treatment && <p className="muted small-print" data-testid="tax-treatment">Tax treatment: {treatment}</p>}</div>
);

const Exceptions = ({ list }) => (
  <div className="exception-list" data-testid="document-exceptions">{list.map((e, i) => (
    <div key={i} className={`exception sev-${e.severity}`}><AlertTriangle size={14} /><div><strong>{e.reason}</strong><p>{e.recommended_action}</p></div></div>))}</div>
);

export const DocumentModal = ({ documentId, onClose, onChanged }) => {
  const [doc, setDoc] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => get(`/documents/${documentId}`).then(setDoc).catch(err => setError(errorText(err))), [documentId]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { const onKey = (e) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey); }, [onClose]);
  useEffect(() => { if (!doc || !["queued", "processing"].includes(doc.status)) return; const t = setTimeout(load, 2000); return () => clearTimeout(t); }, [doc, load]);
  const retry = async () => { try { await post(`/documents/${documentId}/retry`, {}); await load(); onChanged?.(); } catch (err) { setError(errorText(err)); } };
  const [opening, setOpening] = useState(false);
  const viewOriginal = async () => { setOpening(true); setError(""); try { await openOriginal(documentId, doc.original_name, doc.file_type); } catch (err) { setError(err.message); } finally { setOpening(false); } };
  const [split, setSplit] = useState(false);
  const [focus, setFocus] = useState(null);
  const a = doc?.analysis || {};
  const canSplit = doc?.has_original && doc?.file_type === "pdf";
  const details = doc && <>
    {doc.status === "failed" && <div className="failure-box" data-testid="document-failure-reason"><strong>Why it failed</strong><p>{a.failure_reason}</p><strong>What to do next</strong><p>{a.recommended_action}</p></div>}
    {doc.status === "partial" && <div className="partial-box" data-testid="document-partial-summary"><strong>Needs review</strong><p>{a.missing_required?.length ? `Missing required: ${a.missing_required.join(", ").replaceAll("_", " ")}. ` : ""}{a.uncertain_fields?.length ? `Uncertain: ${a.uncertain_fields.join(", ").replaceAll("_", " ")}. ` : ""}{a.recommended_action}</p></div>}
    {["queued", "processing"].includes(doc.status) && <p className="muted">Processing… this view updates automatically.</p>}
    {a.fields?.length > 0 && <div className="detail-section"><span className="eyebrow">EXTRACTED FIELDS{split ? " · CLICK A ROW TO JUMP TO ITS PAGE" : ""}</span><FieldsTable fields={a.fields} onPick={split ? setFocus : null} active={split ? focus?.field_name : null} /></div>}
    {a.line_items?.length > 0 && <div className="detail-section"><span className="eyebrow">LINE ITEMS</span><ItemsTable items={a.line_items} /></div>}
    {(a.tax_components?.length > 0 || a.charges?.length > 0) && <div className="detail-section"><span className="eyebrow">TAX COMPONENTS & CHARGES</span><TaxTable comps={a.tax_components || []} charges={a.charges || []} treatment={a.tax_treatment} /></div>}
    {a.exceptions?.length > 0 && <div className="detail-section"><span className="eyebrow">PROCESSING EXCEPTIONS</span><Exceptions list={a.exceptions} /></div>}
    {a.evidence?.length > 0 && <details className="detail-section"><summary className="eyebrow">SOURCE TEXT BY PAGE</summary>{a.evidence.map(item => <div className="evidence" key={item.page}><span>PAGE {item.page}</span><p>{item.excerpt}</p></div>)}{doc.extracted_text && <pre data-testid="extracted-text">{doc.extracted_text}</pre>}</details>}
    <p className="muted small-print">Processed {formatDate(doc.processed_at || doc.updated_at)} · native PDF text with rule matching · no OCR or AI was used.</p>
  </>;
  return (
    <div className="modal-backdrop" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className={`modal document-modal${split ? " split" : ""}`} data-testid="document-detail-modal">
        <button data-testid="document-close-button" className="modal-close" onClick={onClose}><X size={18} /></button>
        {!doc ? <p className="muted">{error || "Loading document…"}</p> : <>
          <div className="detail-header"><div className="file-icon large"><FileText size={22} /></div><div>
            <span className="eyebrow">DOCUMENT · {(a.document_type || "unknown type").replace("_", " ").toUpperCase()}</span>
            <h2 data-testid="document-detail-name">{doc.original_name}</h2>
            <p className="muted">{doc.relative_path} · {doc.file_type?.toUpperCase()} · {formatBytes(doc.size_bytes)} · {doc.page_count || 0} page(s)</p>
            {a.language && <p className="muted small-print" data-testid="document-language" dir="auto">Language: {a.language.languages?.length ? a.language.languages.map(l => l.name).join(" + ") : "unknown (too little text)"}{a.language.direction !== "ltr" ? ` · ${a.language.direction === "rtl" ? "right-to-left" : "mixed direction"}` : ""}{a.locale?.country_name ? ` · Country evidence: ${a.locale.country_name}` : ""}{a.order_date ? ` · Order date: ${a.order_date.normalized_value || a.order_date.raw_value}` : ""}</p>}
          </div></div>
          <div className="detail-status"><Status status={doc.status} testId="document-detail-status" /><span>Group: <b>{doc.upload_group_name}</b></span><span className="mono">ID {doc.id.slice(0, 8)}</span>
            {canSplit && <button data-testid="side-by-side-toggle" className={split ? "primary-button compact" : "outline-button"} aria-pressed={split} onClick={() => { setSplit(!split); setFocus(null); }}><Columns2 size={14} /> {split ? "Close side-by-side" : "Side-by-side view"}</button>}
            {doc.has_original ? <button data-testid="open-original-button" className="outline-button" onClick={viewOriginal} disabled={opening}><ExternalLink size={14} /> {opening ? "Opening…" : doc.file_type === "pdf" ? "Open original" : "Download original"}</button>
              : <span className="muted" data-testid="original-unavailable">Original file not stored</span>}
            {doc.status !== "success" && !["queued", "processing"].includes(doc.status) && doc.file_type === "pdf" && a.exceptions?.[0]?.exception_type !== "quota_reached" && <button data-testid="retry-document-button" className="outline-button" onClick={retry}><RefreshCcw size={14} /> Re-run</button>}</div>
          {error && <div className="form-error">{error}</div>}
          {split ? <div className="split-view" data-testid="side-by-side-view"><SourcePane doc={doc} focus={focus} onOpenTab={viewOriginal} /><div className="split-details" data-testid="split-details">{details}</div></div> : details}
        </>}
      </div>
    </div>
  );
};
