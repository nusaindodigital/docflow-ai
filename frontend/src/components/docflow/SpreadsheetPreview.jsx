import { useState } from "react";
import { formatValue } from "@/lib/api";

const TABS = [
  { id: "success", label: "Successful", source: "documents", filter: "success" },
  { id: "partial", label: "Partial", source: "documents", filter: "partial" },
  { id: "failed", label: "Failed", source: "documents", filter: "failed" },
  { id: "fields", label: "Extracted Fields", source: "fields" },
  { id: "line_items", label: "Line Items", source: "line_items" },
  { id: "exceptions", label: "Processing Exceptions", source: "exceptions" },
];
const HIDDEN = new Set(["Upload Group ID", "Upload Group"]);
const MONEY = new Set(["Subtotal", "Tax", "Total", "Unit price", "Line total", "Shipping", "Discount"]);

const Cell = ({ value, flag, money }) => {
  if (flag === "missing") return <td className="cell-missing">Missing</td>;
  const text = value === null || value === undefined || value === "" ? "" : String(money ? formatValue(value, "number") : value);
  return <td className={flag === "uncertain" ? "cell-uncertain" : ""} title={text}>{text}{flag === "uncertain" && <em> ?</em>}</td>;
};

export const SpreadsheetPreview = ({ datasets, onOpenDocument }) => {
  const [tab, setTab] = useState("success");
  if (!datasets) return <p className="muted">Loading preview…</p>;
  const rowsFor = (t) => datasets[t.source].rows.filter(r => !t.filter || r.status === t.filter);
  const current = TABS.find(t => t.id === tab);
  const { headers } = datasets[current.source];
  const visible = headers.map((h, i) => [h, i]).filter(([h]) => !HIDDEN.has(h));
  const rows = rowsFor(current);
  return (
    <div className="sheet-preview" data-testid="spreadsheet-preview">
      <p className="muted sheet-hint">This is the exact data written to the XLSX and CSV files. <span className="legend-missing">Missing</span> cells were not found in the document; <span className="legend-uncertain">uncertain</span> values failed a check and need review.</p>
      <div className="sheet-tabs">{TABS.map(t => <button key={t.id} data-testid={`preview-tab-${t.id}`} className={tab === t.id ? "sheet-tab active" : "sheet-tab"} onClick={() => setTab(t.id)}>{t.label}<b>{rowsFor(t).length}</b></button>)}</div>
      <div className="data-table-wrap sheet-wrap">
        {rows.length ? <table className="data-table sheet" data-testid={`preview-table-${tab}`}>
          <thead><tr>{visible.map(([h]) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((r, idx) => <tr key={idx} className="clickable" onClick={() => onOpenDocument(r.cells[0])} data-testid={`preview-row-${tab}-${idx}`}>{visible.map(([h, i]) => <Cell key={h} value={r.cells[i]} flag={r.flags[h]} money={MONEY.has(h)} />)}</tr>)}</tbody>
        </table> : <div className="empty-sheet" data-testid="preview-empty">No rows in this sheet.</div>}
      </div>
    </div>
  );
};
