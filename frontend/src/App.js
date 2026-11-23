import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { BrowserRouter } from "react-router-dom";
import { Layers, LayoutDashboard, Library, LogOut, Moon, Settings2, UploadCloud, WalletCards } from "lucide-react";
import "@/App.css";
import { API, authHeaders, get } from "@/lib/api";
import { UploadModal } from "@/components/docflow/UploadModal";
import { DocumentModal } from "@/components/docflow/DocumentModal";
import Overview from "@/pages/Overview";
import UploadGroups from "@/pages/UploadGroups";
import GroupDetail from "@/pages/GroupDetail";
import LibraryView from "@/pages/LibraryView";
import { Billing, Settings } from "@/pages/AccountPages";

function Auth({ onAuthed }) {
  const [mode, setMode] = useState("login"); const [form, setForm] = useState({ email: "", password: "", name: "", workspace_name: "" }); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async (e) => { e.preventDefault(); setBusy(true); setError(""); try { const response = await axios.post(`${API}/auth/${mode}`, form); localStorage.setItem("docflow_token", response.data.token); onAuthed(response.data); } catch (err) { setError(err.response?.data?.detail || "We couldn't complete that request."); } finally { setBusy(false); } };
  return <main className="auth-shell"><section className="auth-story"><div className="brand-mark"><span>DF</span> DOCFLOW <b>AI</b></div><div><p className="eyebrow">UPLOAD → PROCESS → REVIEW → EXPORT</p><h1>Turn document batches<br /><em>into clean spreadsheets.</em></h1><p className="story-copy">Every upload becomes a traceable group. Every value links back to its source. Nothing is invented.</p></div><div className="story-note"><span className="pulse-dot" /> Native PDF text extraction with required-field validation.</div></section><section className="auth-panel"><div className="auth-card"><div className="mobile-brand brand-mark"><span>DF</span> DOCFLOW <b>AI</b></div><p className="eyebrow">{mode === "login" ? "WELCOME BACK" : "START YOUR WORKSPACE"}</p><h2>{mode === "login" ? "Sign in to DocFlow" : "Create your workspace"}</h2><p className="muted">{mode === "login" ? "Your documents, your evidence, your control." : "Begin with a private workspace for your team."}</p><form onSubmit={submit}>{mode === "register" && <><label>Full name<input data-testid="register-name-input" required value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="Alex Morgan" /></label><label>Workspace name<input data-testid="register-workspace-input" required value={form.workspace_name} onChange={e => setForm({ ...form, workspace_name: e.target.value })} placeholder="Acme Operations" /></label></>}<label>Email address<input data-testid="auth-email-input" required type="email" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} placeholder="you@company.com" /></label><label>Password<input data-testid="auth-password-input" required type="password" minLength="8" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} placeholder="At least 8 characters" /></label>{error && <div className="form-error" data-testid="auth-error">{error}</div>}<button data-testid="auth-submit-button" className="primary-button" disabled={busy}>{busy ? "Opening workspace…" : mode === "login" ? "Sign in" : "Create workspace"}</button></form><button data-testid="auth-mode-toggle" className="text-button" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>{mode === "login" ? "New to DocFlow? Create a workspace" : "Already have an account? Sign in"}</button></div></section></main>;
}

const NAV = [{ id: "overview", label: "Overview", icon: LayoutDashboard }, { id: "groups", label: "Upload groups", icon: Layers }, { id: "documents", label: "Document library", icon: Library }, { id: "billing", label: "Usage & billing", icon: WalletCards }, { id: "settings", label: "Workspace settings", icon: Settings2 }];

function AppShell({ session, onLogout }) {
  const linkedGroup = new URLSearchParams(window.location.search).get("group");
  const [active, setActive] = useState(linkedGroup ? "groups" : "overview"); const [groupId, setGroupId] = useState(linkedGroup); const [dark, setDark] = useState(false);
  const [dashboard, setDashboard] = useState(null); const [groups, setGroups] = useState([]); const [usage, setUsage] = useState(null);
  const [docId, setDocId] = useState(null); const [uploadOpen, setUploadOpen] = useState(false); const [refreshKey, setRefreshKey] = useState(0); const [bulkResult, setBulkResult] = useState(null);
  const load = useCallback(async () => { const [d, g, u] = await Promise.all([get("/dashboard"), get("/upload-groups"), get("/usage")]); setDashboard(d); setGroups(g); setUsage(u); }, []);
  useEffect(() => { load().catch(err => err.response?.status === 401 && onLogout()); }, [active, groupId, refreshKey, load, onLogout]);
  const processing = (dashboard?.metrics?.queued || 0) + (dashboard?.metrics?.processing || 0) > 0;
  useEffect(() => { if (!processing) return; const t = setTimeout(load, 3000); return () => clearTimeout(t); }, [dashboard, processing, load]);
  useEffect(() => { document.documentElement.classList.toggle("dark", dark); }, [dark]);
  useEffect(() => { if (linkedGroup) window.history.replaceState(null, "", window.location.pathname); }, [linkedGroup]);
  const go = (id) => { setActive(id); setGroupId(null); };
  const openGroup = (id) => { setActive("groups"); setGroupId(id); };
  const title = groupId ? "Upload group" : NAV.find(x => x.id === active)?.label;
  return <div className="app-shell">
    <aside className="sidebar"><div className="brand-mark"><span>DF</span> DOCFLOW <b>AI</b></div><div className="workspace-switcher"><div className="workspace-avatar">{session.workspace.name.slice(0, 1)}</div><div><strong data-testid="workspace-name">{session.workspace.name}</strong><small>Private workspace</small></div></div>
      <nav>{NAV.map(({ id, label, icon: Icon }) => <button data-testid={`nav-${id}`} key={id} className={active === id ? "nav-item active" : "nav-item"} onClick={() => go(id)}><Icon size={17} />{label}</button>)}</nav>
      <div className="sidebar-bottom"><div className="adapter-status"><span className="status-dot" /><div><strong>Processing engine</strong><small>{processing ? "Processing documents…" : "Native PDF · idle"}</small></div></div><button data-testid="logout-button" className="nav-item" onClick={onLogout}><LogOut size={17} />Sign out</button></div></aside>
    <main className="content"><header className="topbar"><div><p className="eyebrow">WORKSPACE / {session.user.role.toUpperCase()}</p><h1 data-testid="page-title">{title}</h1></div><div className="top-actions"><button data-testid="theme-toggle" className="icon-button" onClick={() => setDark(!dark)} title="Toggle theme"><Moon size={17} /></button><button data-testid="upload-document-button" className="primary-button compact" onClick={() => setUploadOpen(true)}><UploadCloud size={16} /> Upload documents</button><div className="user-chip"><div className="user-avatar">{session.user.name.slice(0, 1)}</div><span data-testid="user-name">{session.user.name}</span></div></div></header>
      {groupId ? <GroupDetail groupId={groupId} onBack={() => go("groups")} onOpenDocument={setDocId} refreshKey={refreshKey} onResume={(g) => setUploadOpen(g)} onChanged={() => setRefreshKey(k => k + 1)} />
        : active === "overview" ? <Overview dashboard={dashboard} onOpenGroup={openGroup} onViewGroups={() => go("groups")} onUpload={() => setUploadOpen(true)} />
        : active === "groups" ? <UploadGroups groups={groups} onOpen={openGroup} onUpload={() => setUploadOpen(true)} onChanged={() => setRefreshKey(k => k + 1)} bulkResult={bulkResult} setBulkResult={setBulkResult} />
        : active === "documents" ? <LibraryView onOpenDocument={setDocId} refreshKey={refreshKey} />
        : active === "billing" ? <Billing usage={usage} /> : <Settings session={session} />}
    </main>
    {uploadOpen && <UploadModal group={uploadOpen === true ? null : uploadOpen} onClose={() => setUploadOpen(false)} onDone={(id) => { setUploadOpen(false); openGroup(id); setRefreshKey(k => k + 1); }} />}
    {docId && <DocumentModal documentId={docId} onClose={() => setDocId(null)} onChanged={() => setRefreshKey(k => k + 1)} />}
  </div>;
}

function Root() {
  const [session, setSession] = useState(null); const [checking, setChecking] = useState(true);
  useEffect(() => { if (!localStorage.getItem("docflow_token")) return setChecking(false); axios.get(`${API}/me`, { headers: authHeaders() }).then(r => setSession(r.data)).catch(() => localStorage.removeItem("docflow_token")).finally(() => setChecking(false)); }, []);
  const logout = useCallback(() => { localStorage.removeItem("docflow_token"); setSession(null); }, []);
  if (checking) return <div className="loading-screen"><div className="loader-mark">DF</div><span>Opening your workspace…</span></div>;
  return session ? <AppShell session={session} onLogout={logout} /> : <Auth onAuthed={setSession} />;
}

export default function App() { return <BrowserRouter><Root /></BrowserRouter>; }
