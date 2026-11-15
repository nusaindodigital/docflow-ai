import { useState } from "react";
import { FolderUp, UploadCloud, X } from "lucide-react";
import { errorText, post } from "@/lib/api";

const pathOf = (file) => file.webkitRelativePath || file.name;

export const UploadModal = ({ onClose, onDone, group: resumeGroup }) => {
  const [files, setFiles] = useState([]);
  const [name, setName] = useState("");
  const [sent, setSent] = useState(0);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState([]);
  const [doneId, setDoneId] = useState(null);
  const [skipped, setSkipped] = useState(0);
  const add = (list) => { const incoming = Array.from(list); setFiles(prev => [...prev, ...incoming.filter(f => !prev.some(p => pathOf(p) === pathOf(f)))]); };

  const start = async () => {
    setBusy(true); setErrors([]); setSent(0);
    const kinds = new Set(files.map(f => f.webkitRelativePath ? "folder" : f.name.toLowerCase().endsWith(".zip") ? "zip" : "files"));
    const source = kinds.size > 1 ? "mixed" : [...kinds][0];
    try {
      const group = resumeGroup || await post("/upload-groups", { name, source });
      const queue = [...files]; const failed = []; let skipped = 0;
      const worker = async () => { while (queue.length) { const file = queue.shift(); const data = new FormData(); data.append("file", file); data.append("relative_path", pathOf(file));
        try { const r = await post(`/upload-groups/${group.id}/files`, data); skipped += r.documents.filter(d => d.already_uploaded).length; } catch (err) { failed.push(`${pathOf(file)}: ${errorText(err, "upload failed")}`); } setSent(n => n + 1); } };
      await Promise.all([worker(), worker(), worker()]);
      setSkipped(skipped);
      try { await post(`/upload-groups/${group.id}/complete`, {}); }
      catch (err) { failed.push(`Files were uploaded, but the group could not be finished: ${errorText(err)}`); }
      if (failed.length || (resumeGroup && skipped)) { setErrors(failed); setBusy(false); setDoneId(group.id); return; }
      onDone(group.id);
    } catch (err) { setErrors([errorText(err, "Could not create the upload group.")]); setBusy(false); }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal upload-modal" data-testid="upload-modal">
        <button data-testid="upload-close-button" className="modal-close" onClick={onClose} disabled={busy}><X size={18} /></button>
        <span className="eyebrow blue">{resumeGroup ? "INGEST / RESUME INTERRUPTED UPLOAD" : "INGEST / NEW UPLOAD GROUP"}</span>
        <h2>{resumeGroup ? "Add remaining files" : "Upload documents"}</h2>
        {resumeGroup ? <p className="muted" data-testid="resume-upload-note">Adding to <b>{resumeGroup.name}</b>. Files already in this group (same path, name and size) are skipped, so you can safely choose the whole folder again.</p>
          : <p className="muted">Everything you add here becomes one Upload Group with its own report and export. Text-based PDFs are read natively; other files are kept in the report with a clear reason.</p>}
        {!resumeGroup && <label className="field-label">Upload group name<input data-testid="upload-group-name-input" value={name} onChange={e => setName(e.target.value)} placeholder="e.g. May supplier invoices" disabled={busy} /></label>}
        <div className="picker-row">
          <label className="dropzone"><UploadCloud size={24} /><strong>Choose files or ZIP</strong><span>PDF, ZIP, JPG, PNG, DOCX, XLSX, CSV · 25 MB per file</span>
            <input data-testid="upload-file-input" type="file" multiple disabled={busy} onChange={e => { add(e.target.files); e.target.value = ""; }} /></label>
          <label className="dropzone"><FolderUp size={24} /><strong>Choose a folder</strong><span>Folder paths are kept in the report</span>
            <input data-testid="upload-folder-input" type="file" webkitdirectory="" directory="" multiple disabled={busy} onChange={e => { add(e.target.files); e.target.value = ""; }} /></label>
        </div>
        {files.length > 0 && <div className="selected-files" data-testid="selected-files-list">{files.slice(0, 8).map(f => <div key={pathOf(f)}><span>{pathOf(f)}</span><small>{Math.max(1, Math.round(f.size / 1024))} KB</small></div>)}{files.length > 8 && <small>+ {files.length - 8} more</small>}</div>}
        {busy && <div className="upload-progress" data-testid="upload-progress"><div className="progress"><i style={{ width: `${(sent / files.length) * 100}%` }} /></div><small>{sent} of {files.length} sent</small></div>}
        {errors.length > 0 && <div className="form-error" data-testid="upload-errors">{errors.map(e => <div key={e}>{e}</div>)}</div>}
        {doneId && skipped > 0 && <p className="muted" data-testid="upload-skipped-note">{skipped} file(s) were already in this group and were skipped.</p>}
        <div className="modal-actions">
          {doneId && <button data-testid="open-group-after-errors-button" className="outline-button" onClick={() => onDone(doneId)}>Open upload group</button>}
          {files.length > 0 && !busy && !doneId && <button data-testid="clear-files-button" className="text-button" onClick={() => setFiles([])}>Clear selection</button>}
          <button data-testid="confirm-upload-button" className="primary-button" disabled={!files.length || busy || !!doneId} onClick={start}>{busy ? "Uploading…" : `Upload ${files.length || ""} file${files.length === 1 ? "" : "s"}`}</button>
        </div>
      </div>
    </div>
  );
};
