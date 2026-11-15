import { useEffect, useRef, useState } from "react";
import { ExternalLink, FileSearch } from "lucide-react";
import { fetchOriginalUrl } from "@/lib/api";

export const SourcePane = ({ doc, focus, onOpenTab }) => {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true; let created = null;
    fetchOriginalUrl(doc.id).then(u => { created = u; if (alive) setUrl(u); else URL.revokeObjectURL(u); }).catch(err => alive && setError(err.message));
    return () => { alive = false; if (created) URL.revokeObjectURL(created); };
  }, [doc.id]);
  const page = focus?.source_page || 1;
  const pane = useRef(null);
  useEffect(() => { if (focus && window.innerWidth <= 1100) pane.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }, [focus]);
  return (
    <section ref={pane} className={`source-pane${focus ? " has-focus" : ""}`} data-testid="source-pane">
      <div className="source-pane-head">
        <span className="eyebrow">ORIGINAL · PAGE {page} OF {doc.page_count || 1}</span>
        <button data-testid="source-open-tab-button" className="text-button" onClick={onOpenTab}><ExternalLink size={13} /> New tab</button>
      </div>
      {focus && <div className="source-focus" data-testid="source-focus"><FileSearch size={14} /><div><strong>{focus.label}</strong><p>{focus.source_excerpt ? `“${focus.source_excerpt}” on page ${page}` : "No source text was found for this field."}</p></div></div>}
      {error ? <div className="form-error" data-testid="source-pane-error">{error}</div>
        : !url ? <div className="source-loading" data-testid="source-pane-loading">Loading original…</div>
        : <iframe key={page} data-testid="source-pdf-frame" title={`Original: ${doc.original_name}`} src={`${url}#page=${page}&view=FitH`} />}
    </section>
  );
};
