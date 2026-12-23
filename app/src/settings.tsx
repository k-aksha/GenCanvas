import {useEffect, useState} from 'react';
import {AgentAccess} from './agents';
import {api, message} from './api';
import {SetupHelp, TITLE, type Setup} from './setup';
import {setDark, useDark} from './theme';

type Model = {name: string; size: number; parameters: string | null; precision: string | null; online: boolean; loaded: boolean; chosen: boolean; fits: boolean; primary: boolean};
type Online = {available: boolean; providers: {id: string; name: string}[]; connected: {provider: string; model: string} | null};
type Report = {online?: Online; current: string; running: boolean; version: string | null; limit: number; models: Model[]; hidden: {name: string; why: string}[]; checking: boolean; search_model: Omit<Model, 'chosen' | 'fits' | 'primary'> | null; embedder: string};

const gb = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.round(b / 1e6)} MB`);
const facts = (m: {size: number; parameters: string | null; precision: string | null}) => [`${gb(m.size)} on disk`, m.parameters && `${m.parameters} parameters`, m.precision].filter(Boolean).join(', ');

function Appearance() {
  const dark = useDark();
  return (
    <section className="card">
      <label className="choice flip">
        <span><strong>Dark mode</strong><small>Starts the same as your device. Saved in this browser only.</small></span>
        <input type="checkbox" role="switch" checked={dark} onChange={e => setDark(e.target.checked)} />
      </label>
    </section>
  );
}

const send = (method: string, body?: unknown) => ({method, headers: {'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined});

/** Built, but greyed out until the server is started with GENCANVAS_ONLINE=1. */
function BringYourModel({online, onChange}: {online: Online; onChange: (r: Report) => void}) {
  const [provider, setProvider] = useState('');
  const [key, setKey] = useState('');
  const [names, setNames] = useState<string[]>([]);
  const [model, setModel] = useState('');
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const company = online.providers.find(p => p.id === (online.connected?.provider ?? provider))?.name;
  const off = !online.available;
  const reset = () => { setNames([]); setModel(''); setError(''); };
  async function run(doing: string, work: () => Promise<void>) {
    setBusy(doing); setError('');
    try { await work(); } catch (e) { setError(message(e)); }
    setBusy('');
  }
  const look = () => { if (provider && key && !names.length) run('Looking up models…', async () => setNames(await api<string[]>('/settings/online/models', send('POST', {provider, key})))); };
  return (
    <section className={`card ${off ? 'soon' : ''}`} aria-labelledby="bring">
      <header className="heading"><h2 id="bring">Bring your model</h2>{off && <span className="state">Coming soon</span>}</header>
      <p className="caption">Use an online model with your own API key. Text from your documents would be sent to that company. For now, everything is answered on this computer.</p>
      {online.connected ? (
        <div className="choice"><span><strong>{online.connected.model}</strong><small>Text from your documents is sent to {company}</small></span><button className="quiet" onClick={() => run('', async () => onChange(await api<Report>('/settings/online', send('DELETE'))))}>Disconnect</button></div>
      ) : (
        <form onSubmit={e => { e.preventDefault(); run('Testing the model…', async () => { onChange(await api<Report>('/settings/online', send('PUT', {provider, key, model, agreed}))); setKey(''); }); }}>
          <fieldset className="fields" disabled={off || !!busy}>
            <label>Provider<select value={provider} onChange={e => { setProvider(e.target.value); reset(); }}><option value="">Choose a provider</option>{online.providers.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
            <label>API key<input type="password" autoComplete="off" spellCheck={false} placeholder="Paste your key" value={key} onChange={e => { setKey(e.target.value.trim()); reset(); }} onBlur={look} /></label>
            <label>Model<select value={model} disabled={!names.length} onChange={e => setModel(e.target.value)}><option value="">{names.length ? 'Choose a model' : 'Enter a key first'}</option>{names.map(n => <option key={n}>{n}</option>)}</select></label>
            {!off && <label className="agree"><input type="checkbox" checked={agreed} onChange={e => setAgreed(e.target.checked)} />I agree that text from our documents is sent to {company ?? 'this company'}.</label>}
            <button className="primary" disabled={!model || !agreed}>Connect</button>
          </fieldset>
        </form>
      )}
      {busy && <p className="caption" role="status">{busy}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}

export function Settings({guide, setup, start}: {guide: () => void; setup: Setup; start: () => void}) {
  return <div className="stream metrics settings"><Appearance /><AgentAccess guide={guide} /><Models setup={setup} guide={start} /></div>;
}

function Models({setup, guide}: {setup: Setup; guide: () => void}) {
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState('');
  const [switching, setSwitching] = useState('');
  useEffect(() => {
    const load = () => api<Report>('/settings').then(setReport, e => setError(message(e)));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);
  async function choose(model: string) {
    setSwitching(model); setError('');
    try { setReport(await api<Report>('/settings', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({model})})); } catch (e) { setError(message(e)); }
    setSwitching('');
  }
  if (!report) return error ? <p className="error" role="alert">{error}</p> : <p className="caption" role="status">Looking for models…</p>;
  const local = report.models;
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {!report.running ? (
        setup && !setup.ready ? <section className="card setup"><h2>{TITLE[setup.ollama]}</h2><SetupHelp setup={setup} guide={guide} /></section> : <p className="caption" role="status">Looking for Ollama…</p>
      ) : <>
        <section className="card" aria-label="Answering model">
          <h2>Model that answers questions</h2>
          <fieldset disabled={!!switching}>
            <legend className="hidden">Answering model</legend>
            {local.map(m => (
              <label className="choice" key={m.name}>
                <input type="radio" name="model" checked={switching ? switching === m.name : m.chosen} onChange={() => choose(m.name)} />
                <span><strong>{m.name.replace(/:latest$/, '')}</strong>{m.primary && <small className="first">Primary</small>}<small>{facts(m)}</small>{!m.fits && <small className="bad">Too big for the {gb(report.limit)} memory limit</small>}</span>
                <span className="state">{switching === m.name ? 'Testing…' : m.loaded ? 'Loaded now' : 'Not loaded'}</span>
              </label>
            ))}
          </fieldset>
          {report.checking && <p className="caption" role="status">Testing the other installed models…</p>}
          {!!report.hidden.length && <details className="left-out"><summary>{report.hidden.length} installed {report.hidden.length === 1 ? 'model is' : 'models are'} not listed</summary><ul>{report.hidden.map(h => <li key={h.name}><b>{h.name}</b> {h.why}</li>)}</ul></details>}
          {!report.online?.connected && !local.some(m => m.chosen) && <p className="error" role="alert">{report.current} is not installed. Choose another model.</p>}
        </section>
        {!report.search_model && <p className="error" role="alert">{report.embedder} is not installed, so documents cannot be read or searched.</p>}
      </>}
      {report.online && <BringYourModel online={report.online} onChange={setReport} />}
    </>
  );
}
