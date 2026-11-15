import { Layers, UploadCloud } from "lucide-react";
import { formatDate } from "@/lib/api";
import { CountPills, CountsBar } from "@/components/docflow/Status";
import { BulkRecover } from "@/components/docflow/BulkRecover";

export const GroupCard = ({ group, onOpen }) => (
  <button className="group-card" data-testid={`upload-group-card-${group.id}`} onClick={() => onOpen(group.id)}>
    <div className="group-card-top"><div className="file-icon"><Layers size={16} /></div><div><strong>{group.name}</strong><small>{formatDate(group.created_at)} · {group.counts.total} document(s)</small></div>
      <span className={`group-state ${group.upload_state === "interrupted" ? "interrupted" : group.counts.processing_status}`} data-testid={`group-state-${group.id}`}>{group.upload_state === "interrupted" ? "Interrupted" : group.counts.processing_status === "processing" ? `${group.counts.progress}%` : group.counts.processing_status === "empty" ? "Empty" : "Complete"}</span></div>
    <CountsBar counts={group.counts} />
    <CountPills counts={group.counts} prefix={`group-${group.id}`} />
  </button>
);

export default function UploadGroups({ groups, onOpen, onUpload, onChanged, bulkResult, setBulkResult }) {
  return (
    <div className="page-body">
      <div className="library-toolbar"><p className="muted toolbar-copy">Each upload is kept as its own group with a report and export.</p><button data-testid="groups-upload-button" className="primary-button compact" onClick={onUpload}><UploadCloud size={16} /> New upload</button></div>
      <BulkRecover groups={groups} onOpen={onOpen} onChanged={onChanged} result={bulkResult} setResult={setBulkResult} />
      {groups.length ? <div className="group-grid" data-testid="upload-groups-list">{groups.map(g => <GroupCard key={g.id} group={g} onOpen={onOpen} />)}</div>
        : <div className="surface empty-state"><div className="empty-icon"><UploadCloud size={22} /></div><strong>No upload groups yet</strong><p>Upload files, a folder or a ZIP to create your first group.</p><button data-testid="empty-upload-button" className="outline-button" onClick={onUpload}>Start an upload</button></div>}
    </div>
  );
}
