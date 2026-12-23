import {useEffect, useState, type FormEvent} from 'react';
import {api, message} from './api';
import {Code} from './docs';

type Agent = {id: number; name: string; created: string; last_used: string | null; documents: string[] | null; lookups: number};
type Line = {id: number; created: string; agent: string; tool: string; detail: string; ok: number; ms: number};
export type AgentReport = {on: boolean; agents: Agent[]; log: Line[]};
type Doc = {id: number; name: string};

const json = (method: string, body: unknown) => ({method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
const when = (t: string) => new Date(t).toLocaleString('en', {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
const DID: Record<string, string> = {list_documents: 'Listed the documents', search: 'Searched for', read_passage: 'Read passage', list_tables: 'Listed the tables', read_table: 'Read table', ask: 'Asked'};

function Connect({made, done}: {made: {name: string; key: string}; done: () => void}) {
  const url = `${location.origin}/mcp/`;
  return (
    <div className="connect" role="status">
      <h3>Connect {made.name}</h3>
      <p>Copy this now. The key is not shown again.</p>
      <p className="caption">Claude Code, in a terminal:</p>
      <Code text={`claude mcp add --transport http gencanvas ${url} --header "Authorization: Bearer ${made.key}"`} />
      <p className="caption">Cursor and other apps with an mcpServers file:</p>
      <Code text={JSON.stringify({mcpServers: {gencanvas: {url, headers: {Authorization: `Bearer ${made.key}`}}}}, null, 2)} />
      <button className="quiet" onClick={done}>I have copied it</button>
    </div>
  );
}

export function AgentAccess({guide}: {guide: () => void}) {
  const [report, setReport] = useState<AgentReport>();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [error, setError] = useState('');
  const [name, setName] = useState('');
  const [some, setSome] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [made, setMade] = useState<{name: string; key: string}>();
  const [removing, setRemoving] = useState<number>();
  const take = (r: AgentReport) => setReport(r);
  useEffect(() => {
    api<Doc[]>('/documents').then(setDocs, e => setError(message(e)));
    const load = () => api<AgentReport>('/agents').then(take, e => setError(message(e)));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);
  const run = async (work: () => Promise<AgentReport>) => { setError(''); try { take(await work()); } catch (e) { setError(message(e)); } };
  function add(e: FormEvent) {
    e.preventDefault();
    const called = name.trim();
    run(async () => {
      const r = await api<AgentReport & {key: string}>('/agents', json('POST', {name: called, documents: some ? picked : null}));
      setMade({name: called, key: r.key}); setName(''); setSome(false); setPicked([]);
      return r;
    });
  }
  if (!report) return error ? <p className="error" role="alert">{error}</p> : null;
  return (
    <section className="card" aria-label="Agent access">
      <label className="choice flip">
        <span><strong>Agent access</strong><small>Lets AI agents on this computer read your knowledge base through MCP. They cannot change anything.</small></span>
        <input type="checkbox" role="switch" checked={report.on} onChange={e => run(() => api('/agents', json('PUT', {on: e.target.checked})))} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      {report.on && <>
        <p className="alert">If an agent uses an online model, the text it reads leaves this computer. <button className="text" onClick={guide}>Read the guide</button></p>
        {made ? <Connect made={made} done={() => setMade(undefined)} /> : (
          <form onSubmit={add} className="add-agent">
            <div className="fields">
              <label>Agent name<input type="text" value={name} maxLength={60} placeholder="Claude Code" onChange={e => setName(e.target.value)} /></label>
              <label>It may see<select value={some ? 'some' : 'all'} onChange={e => setSome(e.target.value === 'some')}><option value="all">All documents, now and later</option><option value="some">Only the ones I choose</option></select></label>
              <button className="primary" disabled={!name.trim() || (some && !picked.length)}>Create key</button>
            </div>
            {some && <fieldset><legend className="hidden">Documents it may see</legend>{docs.map(d => <label className="choice" key={d.id}><input type="checkbox" checked={picked.includes(d.id)} onChange={e => setPicked(p => (e.target.checked ? [...p, d.id] : p.filter(x => x !== d.id)))} /><span>{d.name}</span></label>)}{!docs.length && <p className="caption">Add a document first.</p>}</fieldset>}
          </form>
        )}
      </>}
      {!!report.agents.length && <ul className="agents">{report.agents.map(a => (
        <li className="choice" key={a.id}>
          <span><strong>{a.name}</strong><small>{a.documents === null ? 'Sees all documents' : a.documents.length ? `Sees ${a.documents.join(', ')}` : 'Its documents were removed, so it sees nothing'}</small><small>{a.last_used ? `Last used ${when(a.last_used)}, ${a.lookups} ${a.lookups === 1 ? 'lookup' : 'lookups'}` : 'Not used yet'}</small></span>
          {removing === a.id
            ? <><button className="danger" onClick={() => { setRemoving(undefined); run(() => api(`/agents/${a.id}`, {method: 'DELETE'})); }}>Remove</button><button onClick={() => setRemoving(undefined)}>Keep</button></>
            : <button className="quiet" aria-label={`Remove ${a.name}`} onClick={() => setRemoving(a.id)}>Remove</button>}
        </li>
      ))}</ul>}
      {!!report.log.length && <details className="left-out"><summary>What agents looked up</summary><ul>{report.log.map(l => <li key={l.id}><b>{l.agent}</b> {DID[l.tool] ?? l.tool}{l.detail && ` ${l.tool === 'search' || l.tool === 'ask' ? `“${l.detail}”` : l.detail}`}, {when(l.created)}{!l.ok && <span className="bad"> (not found or refused)</span>}</li>)}</ul></details>}
    </section>
  );
}
