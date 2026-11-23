import { useCallback, useEffect, useState } from "react";
import { FileText, RefreshCcw } from "lucide-react";
import { get } from "@/lib/api";
import { Status } from "@/components/docflow/Status";

const FILTERS = [["all", "All"], ["success", "Successful"], ["partial", "Partial"], ["failed", "Failed"], ["processing", "Processing"]];

export default function LibraryView({ onOpenDocument, refreshKey }) {
  const [docs, setDocs] = useState([]);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const load = useCallback(() => get("/documents", { search, status }).then(setDocs), [search, status]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load, refreshKey]);
  return (
    <div className="page-body">
      <div className="library-toolbar">
        <div className="search-box"><span>⌕</span><input data-testid="document-search-input" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by filename" /></div>
        <div className="filter-row">{FILTERS.map(([id, label]) => <button key={id} data-testid={`library-filter-${id}`} className={status === id ? "chip-button active" : "chip-button"} onClick={() => setStatus(id)}>{label}</button>)}</div>
        <button data-testid="refresh-documents-button" className="icon-button" onClick={load}><RefreshCcw size={16} /></button>
      </div>
      <section className="surface library-table">
        <div className="table-head lib-cols"><span>DOCUMENT</span><span>UPLOAD GROUP</span><span>STATUS</span><span>ADDED</span></div>
        {docs.length ? docs.map(d => (
          <button data-testid={`document-row-${d.id}`} className="table-row lib-cols" key={d.id} onClick={() => onOpenDocument(d.id)}>
            <span className="document-name"><span className="file-icon"><FileText size={15} /></span><span><strong>{d.original_name}</strong><small>{d.relative_path}</small></span></span>
            <span>{d.upload_group_name || "—"}</span><Status status={d.status} /><span>{new Date(d.created_at).toLocaleDateString()}</span>
          </button>)) : <div className="empty-state"><strong>No documents match</strong><p>Try another filter or upload new files.</p></div>}
      </section>
    </div>
  );
}
