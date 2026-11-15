const LABELS = { success: "Successful", partial: "Partial", failed: "Failed", queued: "Queued", processing: "Processing", valid: "Valid", missing: "Missing", uncertain: "Uncertain" };

export const Status = ({ status, testId }) => <span data-testid={testId || `status-${status}`} className={`status status-${status}`}>{LABELS[status] || status}</span>;

export const CountsBar = ({ counts }) => {
  const total = counts?.total || 0;
  const part = (n) => `${total ? (n / total) * 100 : 0}%`;
  return (
    <div className="counts-bar" data-testid="counts-bar">
      <i className="seg-success" style={{ width: part(counts?.success || 0) }} />
      <i className="seg-partial" style={{ width: part(counts?.partial || 0) }} />
      <i className="seg-failed" style={{ width: part(counts?.failed || 0) }} />
    </div>
  );
};

export const CountPills = ({ counts, prefix }) => (
  <div className="count-pills">
    <span className="pill pill-success" data-testid={`${prefix}-success-count`}>{counts?.success || 0} successful</span>
    <span className="pill pill-partial" data-testid={`${prefix}-partial-count`}>{counts?.partial || 0} partial</span>
    <span className="pill pill-failed" data-testid={`${prefix}-failed-count`}>{counts?.failed || 0} failed</span>
    {(counts?.queued || 0) + (counts?.processing || 0) > 0 && <span className="pill pill-processing" data-testid={`${prefix}-processing-count`}>{counts.queued + counts.processing} processing</span>}
  </div>
);
