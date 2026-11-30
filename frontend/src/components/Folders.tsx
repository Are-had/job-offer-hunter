// Folders.tsx - the search folder in use ('My job search', 'Student job', 'A friend's internship'...), chosen in the top
// bar on every page. Each folder keeps its own websites, CVs, keywords, results and marks; nothing is mixed.
import { useCallback, useEffect, useState } from "react";
import { api, type Folders } from "../api";
import { Toggle, useAction } from "./ui";
import { useShared } from "../state";

export function useFolders() {
  const [data, setData] = useState<Folders | null>(null);
  const load = useCallback(() => api.get<Folders>("/folders").then(setData), []);
  useEffect(() => { load().catch(() => {}); }, [load]);
  return { data, load, setData };
}

/** Every page shows the new folder's websites, settings and results: the simplest is to load the app again. */
const reopen = () => window.location.reload();

export function FolderPicker() {
  const { scan } = useShared();
  const { run, busy } = useAction();
  const { data } = useFolders();
  const [adding, setAdding] = useState(false);
  const running = !!scan?.progress.running;
  if (!data) return null;
  const open = async (id: string) => { if (await run(() => api.post(`/folders/${id}/open`))) reopen(); };
  return (
    <div className="folder-picker">
      <label className="sr-only" htmlFor="folder">Search folder</label>
      <span className="muted small" aria-hidden>Folder</span>
      <select id="folder" value={data.active} disabled={running || busy} onChange={(e) => open(e.target.value)}
        title={running ? "A search is running: wait for it to end to change folders" : "Each folder keeps its own websites, CVs, keywords and results"}>
        {data.folders.map((f) => <option key={f.id} value={f.id}>{f.name} — {f.relevant} relevant, {f.applied} applied</option>)}
      </select>
      <button className="btn small" disabled={running || busy} onClick={() => setAdding((x) => !x)} aria-expanded={adding}>＋ New folder</button>
      {adding && <NewFolder onClose={() => setAdding(false)} />}
    </div>
  );
}

function NewFolder({ onClose }: { onClose: () => void }) {
  const { run, busy } = useAction();
  const [name, setName] = useState("");
  const [copySettings, setCopySettings] = useState(true);
  const [copyWebsites, setCopyWebsites] = useState(true);
  const create = async () => {
    if (await run(() => api.post("/folders", { name, copy_settings: copySettings, copy_websites: copyWebsites }))) reopen();
  };
  return (
    <div className="popover" role="dialog" aria-label="New search folder">
      <label className="field">Name of the new search
        <input type="text" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Student job · Internship of Ziyad…"
          onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) create(); if (e.key === "Escape") onClose(); }} /></label>
      <Toggle checked={copySettings} onChange={setCopySettings} label="Start from this folder's search settings"
        help="Its search mode, keywords, offer types and your details. Never its CVs, results or marks." />
      <Toggle checked={copyWebsites} onChange={setCopyWebsites} label="Copy its career websites" />
      <p className="muted small">The new folder has its own CVs, results and marks: add the CV of this search on the Search page.
        The AI model, keys and quotas are shared by every folder.</p>
      <div className="row">
        <button className="btn primary" disabled={!name.trim() || busy} onClick={create}>Create and open</button>
        <button className="btn" onClick={onClose}>Cancel</button>
      </div>
    </div>
  );
}

/** Settings → Search folders: rename or delete them. */
export function FolderManager() {
  const { run, busy } = useAction();
  const { data, setData } = useFolders();
  const [names, setNames] = useState<Record<string, string>>({});
  if (!data) return <span className="spinner" aria-label="Loading" />;
  const rename = async (id: string) => {
    const r = await run(() => api.put<Folders>(`/folders/${id}`, { name: names[id] }), "Renamed");
    if (r) { setData(r); setNames((n) => { const { [id]: _, ...rest } = n; return rest; }); }
  };
  const remove = async (id: string, name: string) => {
    if (!confirm(`Delete the folder “${name}” and everything in it (its websites, CVs list, results, applications and statistics)?`)) return;
    if (await run(() => api.del(`/folders/${id}`), "Folder deleted")) reopen();
  };
  return (
    <section className="card">
      <p className="muted small" style={{ marginTop: 0 }}>Each search folder keeps its own career websites, CVs, keywords and
        offer types, results, applications and statistics. The AI model, the API keys and their quotas are shared. The folder in
        use is chosen in the top bar.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>folder</th><th className="num">websites</th><th className="num">CVs</th><th className="num">relevant</th><th className="num">applied</th><th></th></tr></thead>
        <tbody>{data.folders.map((f) => (
          <tr key={f.id}>
            <td><div className="row" style={{ flexWrap: "nowrap" }}>
              <input type="text" value={names[f.id] ?? f.name} onChange={(e) => setNames((n) => ({ ...n, [f.id]: e.target.value }))}
                onKeyDown={(e) => e.key === "Enter" && rename(f.id)} aria-label={`Name of ${f.name}`} />
              {names[f.id] !== undefined && names[f.id] !== f.name &&
                <button className="btn small" disabled={busy || !names[f.id].trim()} onClick={() => rename(f.id)}>Rename</button>}
            </div>{f.active && <span className="chip green" style={{ marginTop: 6, display: "inline-block" }}>in use</span>}</td>
            <td className="num">{f.sites}</td><td className="num">{f.cvs}</td><td className="num">{f.relevant}</td><td className="num">{f.applied}</td>
            <td>{f.id === "main" ? <span className="faint small">first folder</span>
              : <button className="btn small danger" disabled={busy} onClick={() => remove(f.id, f.name)}>Delete</button>}</td>
          </tr>
        ))}</tbody>
      </table></div>
    </section>
  );
}
