import { useState } from "react";
import { Download, FileArchive, FileJson, FileSpreadsheet } from "lucide-react";
import { downloadExport } from "@/lib/api";

const CSVS = [["documents", "Documents"], ["fields", "Extracted fields"], ["line_items", "Line items"], ["exceptions", "Exceptions"]];

export const ExportPanel = ({ groupId, counts }) => {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [supplier, setSupplier] = useState(false);
  const blocked = counts?.processing_status !== "completed";
  const run = async (key, format, dataset) => {
    setBusy(key); setError("");
    try { await downloadExport(groupId, format, dataset, ["xlsx", "zip"].includes(format) && supplier ? { supplier_summary: true } : {}); }
    catch (err) { setError(err.response?.status === 409 ? "Export is available once every document has finished processing." : "Export failed. Please try again."); }
    finally { setBusy(""); }
  };
  return (
    <section className="surface export-panel" data-testid="export-panel">
      <div><span className="eyebrow">EXPORT THIS UPLOAD GROUP</span><h3>Business-ready files</h3>
        <p className="muted">{blocked ? "Exports unlock when processing finishes." : "One workbook with Overview, Successful, Partial and Failed sheets plus Fields, Line Items and Exceptions."}</p></div>
      <div className="export-actions">
        <button data-testid="export-xlsx-button" className="primary-button compact" disabled={blocked || !!busy} onClick={() => run("xlsx", "xlsx")}><FileSpreadsheet size={15} />{busy === "xlsx" ? "Preparing…" : "Excel workbook"}</button>
        <button data-testid="export-zip-button" className="outline-button" disabled={blocked || !!busy} onClick={() => run("zip", "zip")}><FileArchive size={15} />{busy === "zip" ? "Preparing…" : "Full ZIP package"}</button>
        <button data-testid="export-json-button" className="outline-button" disabled={blocked || !!busy} onClick={() => run("json", "json")}><FileJson size={15} />JSON</button>
      </div>
      <div className="csv-row"><span>CSV datasets</span>{CSVS.map(([key, label]) => <button key={key} data-testid={`export-csv-${key}-button`} className="chip-button" disabled={blocked || !!busy} onClick={() => run(key, "csv", key)}><Download size={12} />{label}</button>)}</div>
      <label className="supplier-toggle"><input type="checkbox" data-testid="export-supplier-summary-checkbox" checked={supplier} onChange={e => setSupplier(e.target.checked)} /> Add a Supplier Summary sheet to the Excel workbook and ZIP (invoice spend by supplier and currency)</label>
      {error && <div className="form-error" data-testid="export-error">{error}</div>}
    </section>
  );
};
