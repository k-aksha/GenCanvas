import {useEffect, useState} from 'react';
import {api} from './api';
import {Icon} from './icons';

type Report = {ollama: 'missing' | 'stopped' | 'running'; ready: boolean; models: {name: string; job: string; here: boolean | null}[]};
export type Setup = Report | undefined;

/** Whether answers can be made at all. Looks often while something is missing, so the page goes on by itself once it is there. */
export function useSetup(): Setup {
  const [s, setS] = useState<Report>();
  useEffect(() => {
    let timer = 0, on = true;
    const look = async () => {
      const r = await api<Report>('/setup').catch(() => undefined);  // no server: the page already says so
      if (!on) return;
      if (r) setS(old => (JSON.stringify(old) === JSON.stringify(r) ? old : r));
      timer = window.setTimeout(look, r?.ready ? 20000 : 3000);
    };
    look();
    return () => { on = false; clearTimeout(timer); };
  }, []);
  return s;
}

export const TITLE = {missing: 'Install Ollama first', stopped: 'Open Ollama', running: 'Add the missing model'};

/** What to do, in one step. Each case says whether anything has to be installed. */
export function SetupHelp({setup, guide}: {setup: Report; guide?: () => void}) {
  const by = guide && <button className="text" onClick={guide}>See the steps</button>;
  const gone = setup.models.filter(m => m.here === false);
  if (setup.ollama === 'missing') return <>
    <p>Ollama is a free program that runs the models on this computer. It is not installed yet, and GenCanvas cannot answer without it.</p>
    <p><a className="button primary" href="https://ollama.com/download" target="_blank" rel="noreferrer">Get Ollama</a></p>
    <p className="caption">Install it and open it once. This page notices by itself. {by}</p>
  </>;
  if (setup.ollama === 'stopped') return <p>It is already installed, so there is nothing to download. Open the Ollama app and this page goes on by itself.</p>;
  return <>
    <p>Ollama is running, so you do not need to install it. {gone.length > 1 ? 'These models are' : 'This model is'} still missing:</p>
    <ul className="bullets">{gone.map(m => <li key={m.name}><strong>{m.name}</strong>, which {m.job}</li>)}</ul>
    <p>On a Mac or Linux, stop GenCanvas in the terminal and run <code>./gencanvas</code> again. It asks before it downloads. On Windows, add {gone.length > 1 ? 'them' : 'it'} by hand. {by}</p>
  </>;
}

/** Everything GenCanvas needs on this computer, and whether it is there. */
export function Checklist({setup}: {setup: Report}) {
  const rows: {name: string; job: string; ok: boolean; state: string}[] = [
    {name: 'Ollama', job: 'runs the models', ok: setup.ollama === 'running', state: {missing: 'Not installed', stopped: 'Installed, not open', running: 'Running'}[setup.ollama]},
    ...setup.models.map(m => ({name: m.name, job: m.job, ok: !!m.here, state: m.here ? 'Installed' : m.here === false ? 'Missing' : 'Checked once Ollama is open'})),
  ];
  return <ul className="needs">{rows.map(r => <li key={r.name} className={r.ok ? 'ok' : ''}><span className="tick" aria-hidden="true">{r.ok && <Icon name="check" />}</span><span><strong>{r.name}</strong><small>{r.job}</small></span><em>{r.state}</em></li>)}</ul>;
}
