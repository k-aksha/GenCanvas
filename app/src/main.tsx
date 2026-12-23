import {Component, StrictMode, useEffect, useRef, useState, type FormEvent, type ReactNode} from 'react';
import {createRoot} from 'react-dom/client';
import type {Actions} from './actions';
import {api, message} from './api';
import {command, type Command, type Place} from './commands';
import {Components} from './components';
import {Docs} from './docs';
import {AddDocuments, Documents, useUploads, type Doc} from './documents';
import {History} from './history';
import {Icon} from './icons';
import {Metrics} from './metrics';
import {ALT, TOUCH} from './keys';
import {Ring, useAlt, type Opened} from './ring';
import {Settings} from './settings';
import {Surface, report} from './surface';
import {Orb, type Mood} from './orb';
import {SetupHelp, TITLE, useSetup} from './setup';
import {Tour, Welcome, isNew} from './tour';
import {useVoice, type Voice} from './voice';
import './style.css';

type Passage = {doc: string; page: number; before: string; match: string; after: string};
type Step = {question: string; searches: string[]; covered: 'yes' | 'partly' | 'no' | null; passages: number; documents: number; table: string | null};
type Answer = {id: number; question: string; messages: any[]; meta: {log?: number; seconds?: number; view?: string; passages?: Passage[]; steps?: Step[]}; reused?: string};

class Guard extends Component<{children: ReactNode; log?: number}, {failed: boolean}> {
  state = {failed: false};
  static getDerivedStateFromError() { return {failed: true}; }
  componentDidCatch(e: Error) { report(this.props.log, false, e.message); }
  render() { return this.state.failed ? <p className="error">This answer could not be drawn.</p> : this.props.children; }
}

function Passages({items}: {items: Passage[]}) {
  return (
    <details className="passages" onToggle={e => e.currentTarget.querySelectorAll('blockquote').forEach(b => { b.scrollTop = b.querySelector('mark')!.offsetTop - 48; })}>
      <summary>Show passages</summary>
      <p className="caption">The parts of your documents closest to this answer. Read around the bracketed sentence to check the meaning.</p>
      {items.map((p, i) => (
        <figure key={i}>
          <figcaption>{p.doc}, page {p.page}</figcaption>
          <blockquote tabIndex={0}>{p.before}<mark>{p.match}</mark>{p.after}</blockquote>
        </figure>
      ))}
    </details>
  );
}

const VERDICT = {yes: 'the sources answer it', partly: 'the sources answer part of it', no: 'the sources do not say'};

/** What was looked up, where, and how good the evidence was judged to be. */
function Steps({items}: {items: Step[]}) {
  return (
    <details className="passages">
      <summary>How this was answered</summary>
      {items.map((s, i) => (
        <dl key={i}>
          {items.length > 1 && <div><dt>Asked</dt><dd>{s.question}</dd></div>}
          <div><dt>Searched for</dt><dd>{s.searches.map(q => `“${q}”`).join(', then ')}</dd></div>
          <div><dt>Looked in</dt><dd>{s.passages} passages from {s.documents} {s.documents === 1 ? 'document' : 'documents'}{s.table && `, and the table “${s.table}”`}</dd></div>
          {s.covered && <div><dt>Evidence</dt><dd>Judged by the local model: {VERDICT[s.covered]}</dd></div>}
        </dl>
      ))}
    </details>
  );
}

/** Asks and reports each step the server says it is on. */
async function askStream(question: string, onStage: (s: string) => void): Promise<Answer> {
  const r = await fetch('/api/ask/stream', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({question})})
    .catch(() => { throw new Error('Cannot reach the server. Is it running?'); });
  if (!r.ok || !r.body) throw new Error(`The server returned an error (${r.status}).`);
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = '';
  for (;;) {
    const {done, value} = await reader.read().catch(() => ({done: true, value: undefined}));
    if (done) throw new Error('The connection was lost before the answer arrived.');
    const lines = (rest + value).split('\n');
    rest = lines.pop()!;
    for (const line of lines) {
      const e = JSON.parse(line);
      if (e.error) throw new Error(e.error);
      if (e.answer) return e.answer;
      onStage(e.stage);
    }
  }
}

type Pending = {question: string; stage: string; error?: string};

/** One question fills the canvas: asked in the headline, answered below it. */
function Turn({question, children}: {question: string; children: ReactNode}) {
  return <section className="turn"><h1>{question}</h1>{children}</section>;
}

/** Seconds since the question was asked: proof of life without a looping animation. */
function Elapsed() {
  const [s, setS] = useState(0);
  useEffect(() => { const t = setInterval(() => setS(v => v + 1), 1000); return () => clearInterval(t); }, []);
  return <span className="elapsed" aria-hidden="true">{s} s</span>;
}

function PendingTurn({item, retry, dismiss}: {item: Pending; retry: () => void; dismiss: () => void}) {
  return (
    <Turn question={item.question}>
      {item.error ? (
        <article className="card">
          <p className="error" role="alert">{item.error}</p>
          <div className="confirm"><button className="primary" onClick={retry}>Try again</button><button onClick={dismiss}>Dismiss</button></div>
        </article>
      ) : (
        <article className="card" aria-busy="true">
          <div className="working"><Orb mood="thinking" /><p className="stage" role="status"><span key={item.stage}>{item.stage}…</span></p><Elapsed /></div>
          <div className="skeleton" aria-hidden="true"><i /><i /><i /><b /></div>
        </article>
      )}
    </Turn>
  );
}

function AnswerTurn({answer: a, remove, actions}: {answer: Answer; remove: (id: number) => void; actions: Actions}) {
  return (
    <Turn question={a.question}>
      <div className="answer">
        <article className="card">
          <Guard log={a.meta.log}><Surface messages={a.messages} log={a.meta.log} actions={actions} /></Guard>
          {!!a.meta.passages?.length && <Passages items={a.meta.passages} />}
          {!!a.meta.steps?.length && <Steps items={a.meta.steps} />}
        </article>
        <p className="under">
          {a.reused ? <span>Saved answer from {new Date(a.reused).toLocaleDateString('en', {month: 'long', day: 'numeric'})}. Your documents have not changed since.</span>
            : a.meta.seconds != null && <span>Answered in {a.meta.seconds} s</span>}
          <button className="quiet" onClick={() => remove(a.id)} aria-label={`Remove answer: ${a.question}`}>Remove</button>
        </p>
      </div>
    </Turn>
  );
}

const isChart = (a: Answer) => /"component":"(\w+Chart|Heatmap|Gauge)"/.test(JSON.stringify(a.messages));

// 'components' is in no menu: it is a check for developers, opened at /?components
type Page = 'canvas' | 'add' | 'documents' | 'history' | 'parsing' | 'ui' | 'settings' | 'components' | 'docs';
const TITLES = {add: 'Add documents', documents: 'Knowledge base', history: 'History', parsing: 'Metrics', ui: 'Metrics', settings: 'Settings', components: 'Components', docs: 'Docs'};
const within = (t: EventTarget | null, what: string) => !!(t as HTMLElement | null)?.closest?.(what);

/** What is being heard, or why nothing is. */
function Heard({voice, idle}: {voice: Voice; idle?: ReactNode}) {
  if (voice.note === 'get') return <p className="heard caption">Talking needs the browser’s English speech pack. It is downloaded once, and your voice then stays on this computer. <button className="secondary" onClick={voice.install}>Download it</button> <button onClick={voice.quiet}>Not now</button></p>;
  if (voice.note) return <p className="heard caption" role="status">{voice.note}</p>;
  if (voice.on) return <p className="heard" role="status"><Icon name="mic" />{voice.words || 'Listening…'}</p>;
  return idle ? <p className="heard caption">{idle}</p> : null;
}

function App() {
  const [page, setPage] = useState<Page>(location.search === '?components' ? 'components' : 'canvas');
  const [docs, setDocs] = useState<Doc[]>();  // undefined until the server has said
  const [answers, setAnswers] = useState<Answer[]>([]);  // everything saved, newest first
  const [shown, setShown] = useState<number>();  // the answer on the canvas; none on every visit
  const [guide, setGuide] = useState('start');
  const [typing, setTyping] = useState(false);  // whether an empty canvas has the question field
  const [question, setQuestion] = useState('');
  const [pending, setPending] = useState<Pending>();
  const [error, setError] = useState('');
  const [ring, setRing] = useState<Opened>();
  const [intro, setIntro] = useState<'welcome' | 'tour' | undefined>(() => (isNew() && location.search !== '?components' ? 'welcome' : undefined));
  const [stop, setStop] = useState<Place>();  // the piece of the ring the tour is talking about
  const point = useRef<Place>(undefined);
  const box = useRef<HTMLInputElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const reload = () => api<Doc[]>('/documents').then(d => { setDocs(d); setError(''); }, e => setError(message(e)));
  const uploads = useUploads(reload);
  const setup = useSetup();
  const working = !!pending && !pending.error;
  const answer = answers.find(a => a.id === shown);
  const empty = !answer && !pending;

  useEffect(() => { api<Answer[]>('/board').then(setAnswers, e => setError(message(e))); }, []);
  useEffect(() => { stage.current?.scrollTo(0, 0); }, [shown, pending?.question]);

  function go(to: Page) { setPage(to); setRing(undefined); setError(''); }
  const write = () => { setTyping(true); setTimeout(() => box.current?.focus()); };
  function fresh() { setShown(undefined); if (!working) setPending(undefined); setQuestion(''); setTyping(false); go('canvas'); }
  function open(a: Answer) { setShown(a.id); if (!working) setPending(undefined); go('canvas'); }
  function openRing(how: Opened) {
    setRing(how);
  }
  function run(c: Command) {
    if (c === 'menu') openRing('key');
    else if (c === 'close') { if (ring) setRing(undefined); else if (page !== 'canvas') go('canvas'); }
    else if (c === 'new') { fresh(); if (!voice.on) write(); }
    else if (c === 'metrics') go('parsing');
    else if (c === 'start') { fresh(); setIntro('welcome'); }
    else go(c);
  }

  async function ask(q: string) {
    if (!q || working) return;
    if (setup && !setup.ready) { if (page !== 'canvas') go('canvas'); setShown(undefined); setPending(undefined); setQuestion(q); return; }  // the canvas says what to do, and the question is kept
    if (docs && !docs.length) { go('add'); setError('Add a document first, then ask about it.'); return; }
    if (q.length > 500) { setError('That question is longer than 500 characters. Shorten it and ask again.'); return; }
    go('canvas'); setPending({question: q, stage: 'Starting'}); setQuestion('');
    try {
      const a = await askStream(q, stage => setPending({question: q, stage}));
      setAnswers(l => [a, ...l.filter(x => x.id !== a.id)].sort((x, y) => y.id - x.id));  // a saved answer is in the list already
      setShown(a.id); setPending(undefined);
    } catch (err) { setPending({question: q, stage: '', error: message(err)}); }
  }
  /** One question at a time. After something was opened it goes on listening, for "open the menu" and then "add a document". */
  const voice = useVoice(said => {
    const c = command(said);
    if (!c) { ask(said); return false; }
    run(c);
    return c !== 'close' && c !== 'start';
  });
  const mood: Mood = voice.on ? 'listening' : working ? 'thinking' : setup && !setup.ready ? 'asleep' : 'idle';
  const talk = () => { setRing(undefined); voice.toggle(); };

  async function remove(id: number) {
    try { await api(`/board/${id}`, {method: 'DELETE'}); setAnswers(l => l.filter(a => a.id !== id)); setShown(undefined); } catch (err) { setError(message(err)); }
  }
  async function cleared() { setAnswers(await api<Answer[]>('/board')); setShown(undefined); }

  useAlt({open: openRing, isOpen: !!ring, close: () => setRing(undefined), choose: () => { if (!point.current) return false; run(point.current); return true; }});
  useEffect(() => {
    const pick = (e: Event) => run((e as CustomEvent<Place>).detail);
    const key = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || ring || document.querySelector('dialog[open]')) return;
      if (e.key === 'Escape') {
        if (voice.on || voice.note) { voice.stop(); voice.quiet(); }
        else if (page !== 'canvas') { if (!(e.target as HTMLInputElement).value) go('canvas'); }
        else if (question) setQuestion('');
        else if (!working) fresh();
        return;
      }
      const blank = e.target === box.current && !question;  // an empty question field counts as the canvas
      if (page !== 'canvas' || !blank && within(e.target, 'input, textarea, select, [role=slider], [role=tablist]')) return;
      const at = answers.findIndex(a => a.id === shown);
      if (e.key === ' ' && !question) { if (within(e.target, 'button, summary, a')) return; e.preventDefault(); if (!e.repeat) voice.toggle(); }
      else if (e.key === 'ArrowLeft' && !working && answers[at + 1]) open(answers[at + 1]);  // back in time
      else if (e.key === 'ArrowRight' && !working && at > 0) open(answers[at - 1]);
      else if (e.key.length === 1 && !blank) { e.preventDefault(); setQuestion(q => q + e.key); write(); }  // just start typing
    };
    addEventListener('keydown', key); addEventListener('gencanvas:open', pick);
    return () => { removeEventListener('keydown', key); removeEventListener('gencanvas:open', pick); };
  });

  // What buttons inside an answer can do.
  const actions: Actions = {ask: docs?.length ? ask : undefined, open_documents: () => go('documents'), busy: working};
  const reading = uploads.active ? `Reading ${uploads.active === 1 ? '1 file' : `${uploads.active} files`}. You can keep asking questions.` : '';

  return (
    <div className="frame">
      <div className="app">
        <header className="bar top">
          <button className="brand" onClick={fresh} aria-label="GenCanvas, new canvas"><Orb /><strong>GenCanvas</strong></button>
          {page !== 'canvas' && <h1 className="clip">{TITLES[page]}</h1>}
          <span className="space" />
          {page === 'canvas' ? <button className="secondary" onClick={() => run('start')}>Getting started</button> : <>
            <button className="secondary" onClick={() => openRing('key')}>Menu {!TOUCH && <kbd>{ALT}</kbd>}</button>
            <button onClick={() => go('canvas')}>Close {!TOUCH && <kbd>Esc</kbd>}</button>
          </>}
        </header>
        {error && <p className="error page" role="alert">{error}</p>}
        {page !== 'canvas' && (voice.on || voice.note) && <div className="aside"><Heard voice={voice} /></div>}

        {page === 'canvas' ? <>
          <main className="stream" ref={stage}>
            {pending ? <PendingTurn item={pending} retry={() => ask(pending.question)} dismiss={() => setPending(undefined)} />
              : answer ? <AnswerTurn key={answer.id} answer={answer} remove={remove} actions={actions} />
              : (
                <div className="centre">
                  <button className="orb-button" data-tour="mark" aria-label="Open the menu" aria-haspopup="menu" onPointerEnter={e => { if (e.pointerType === 'mouse' && !ring && !intro) openRing('hover'); }} onClick={() => (voice.on ? voice.stop() : openRing('key'))}><Orb mood={mood} level={voice.level} follow /></button>
                  <div className="below">{setup && !setup.ready ? <section className="card setup" aria-label="Setup"><h2>{TITLE[setup.ollama]}</h2><SetupHelp setup={setup} guide={() => { setGuide('start'); go('docs'); }} /></section> : <Heard voice={voice} idle={TOUCH ? 'Tap the orb to get started.' : <>Move your cursor here or press <kbd>{ALT}</kbd> to get started.<br />{voice.can && <>Press <kbd>Space</kbd> to talk, or just</>}{!voice.can && 'Or just'} start typing.</>} />}</div>
                </div>
              )}
          </main>
          {(!empty || typing || reading || uploads.error) && (
            <div className="dock">
              {reading && <p className="caption" role="status">{reading}</p>}
              {uploads.error && <p className="error" role="alert">{uploads.error}</p>}
              {!empty && !voice.on && <Heard voice={voice} />}
              {(!empty || typing) && (
                <form className="ask" onSubmit={(e: FormEvent) => { e.preventDefault(); ask(question.trim()); }}>
                  <button type="button" className="orb-button small" aria-label="Open the menu" aria-haspopup="menu" title={TOUCH ? 'Menu' : `Menu (${ALT})`} onClick={() => openRing('key')}><Orb mood={mood} level={voice.level} /></button>
                  {!empty && voice.on ? <Heard voice={voice} />
                    : <input ref={box} aria-label="Question" placeholder={voice.can && !TOUCH ? 'Ask, or press Space to talk' : 'Ask about your documents'} value={question} onChange={e => { setQuestion(e.target.value); if (voice.note) voice.quiet(); }} onBlur={() => { if (!question) setTyping(false); }} maxLength={500} />}
                  <button type="button" className="icon talk" aria-pressed={voice.on} aria-label={voice.on ? 'Stop listening' : 'Talk'} onMouseDown={e => e.preventDefault()} onClick={voice.toggle}><Icon name="mic" /></button>
                  <button className="send" aria-label="Ask" disabled={!question.trim() || working}><Icon name="send" /></button>
                </form>
              )}
            </div>
          )}
        </> : (
          <main className="page">
            {setup && !setup.ready && (page === 'add' || page === 'documents') && <div className="card setup"><h2>{TITLE[setup.ollama]}</h2><SetupHelp setup={setup} guide={() => { setGuide('start'); go('docs'); }} /></div>}
            {page === 'add' ? <AddDocuments docs={docs ?? []} uploads={uploads} done={() => { fresh(); write(); }} />
              : page === 'documents' ? <Documents docs={docs ?? []} reload={reload} uploads={uploads} />
              : page === 'history' ? <History answers={answers} isChart={isChart} open={open} cleared={cleared} />
              : page === 'settings' ? <Settings setup={setup} start={() => { setGuide('start'); go('docs'); }} guide={() => { setGuide('agents'); go('docs'); }} />
              : page === 'docs' ? <Docs page={guide} go={setGuide} />
              : page === 'components' ? <Components />
              : <>
                <div className="switch" role="group" aria-label="Which metrics">
                  <button aria-pressed={page === 'parsing'} onClick={() => go('parsing')}>Parsing</button><button aria-pressed={page === 'ui'} onClick={() => go('ui')}>Generated UI</button>
                </div>
                <Metrics key={page} kind={page} open={id => { const a = answers.find(x => x.id === id); if (a) open(a); }} />
              </>}
          </main>
        )}

        {(ring || stop) && <Ring opened={ring ?? 'key'} shown={stop} point={point} close={() => setRing(undefined)} pick={run} mood={mood} level={voice.level} talk={talk} hearing={voice.on ? voice.words || 'Say what to open' : undefined} />}
        {intro === 'welcome' && <Welcome docs={docs ?? []} uploads={uploads} setup={setup} guide={() => { setIntro(undefined); setGuide('start'); go('docs'); }} close={() => setIntro(undefined)} tour={() => { fresh(); setIntro('tour'); }} />}
        {intro === 'tour' && <Tour show={setStop} close={() => { setIntro(undefined); setStop(undefined); }} />}
      </div>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
