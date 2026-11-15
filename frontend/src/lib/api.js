import axios from "axios";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
export const authHeaders = () => ({ Authorization: `Bearer ${localStorage.getItem("docflow_token") || ""}` });
export const get = (path, params) => axios.get(`${API}${path}`, { headers: authHeaders(), params }).then(r => r.data);
export const post = (path, body, extra = {}) => axios.post(`${API}${path}`, body, { headers: { ...authHeaders(), ...extra } }).then(r => r.data);
export const errorText = (err, fallback = "Something went wrong.") => err?.response?.data?.detail || fallback;
export const formatBytes = (bytes = 0) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
export const formatValue = (value, type) => type === "number" && typeof value === "number" ? value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : value;
export const formatDate = (iso) => iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";

export async function fetchOriginalUrl(documentId) {
  try {
    const response = await axios.get(`${API}/documents/${documentId}/original`, { headers: authHeaders(), responseType: "blob" });
    return URL.createObjectURL(response.data);
  } catch (err) {
    const detail = err?.response?.data instanceof Blob ? JSON.parse(await err.response.data.text()).detail : null;
    throw new Error(detail || "The original file could not be opened.");
  }
}

export async function openOriginal(documentId, name, fileType) {
  const viewer = fileType === "pdf" ? window.open("", "_blank") : null;
  try {
    const url = await fetchOriginalUrl(documentId);
    if (viewer) {
      viewer.document.title = name;
      viewer.document.body.style.margin = "0";
      const frame = viewer.document.createElement("iframe");
      frame.title = name; frame.src = url; frame.style.cssText = "border:0;width:100vw;height:100vh;display:block";
      viewer.document.body.appendChild(frame);
    }
    else { const link = document.createElement("a"); link.href = url; link.download = name; link.click(); }
    setTimeout(() => URL.revokeObjectURL(url), viewer ? 30 * 60000 : 60000);
  } catch (err) {
    viewer?.close();
    throw err;
  }
}

export async function downloadExport(groupId, format, dataset, extra = {}) {
  const response = await axios.get(`${API}/upload-groups/${groupId}/export`, { headers: authHeaders(), params: { format, dataset, ...extra }, responseType: "blob" });
  const match = /filename="?([^";]+)"?/.exec(response.headers["content-disposition"] || "");
  const url = URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = url; link.download = match ? match[1] : `docflow-export.${format}`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}
