import {useEffect, useLayoutEffect, useRef, useState, type ReactNode} from 'react';
import type {Place} from './commands';
import {FilePicker, Progress, type Doc, type Uploads} from './documents';
import {Icon} from './icons';
import {ALT, TOUCH} from './keys';
import {Checklist, SetupHelp, TITLE, type Setup} from './setup';

const KEY = 'welcomed';
/** Each browser sees the welcome once. With storage blocked it stays away, rather than coming back on every visit. */
export const isNew = () => { try { return !localStorage.getItem(KEY); } catch { return false; } };
const seen = () => { try { localStorage.setItem(KEY, '1'); } catch { /* storage is blocked */ } };

/** A dialog the browser keeps focus inside. Escape closes it. */
function useDialog(onClose: () => void) {
  const box = useRef<HTMLDialogElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const d = box.current!;
    const cancel = (e: Event) => { if (e.target === d) { e.preventDefault(); close.current(); } };  // a file picker inside sends its own cancel
    d.showModal();
    d.addEventListener('cancel', cancel);
    return () => { d.removeEventListener('cancel', cancel); d.close(); };
  }, []);
  return box;
}

const EXAMPLES = [
  ['chart', 'How did our costs change each month?', 'Draws a chart'],
  ['table', 'List the unpaid invoices', 'Makes a table'],
  ['text', 'How much notice does the contract ask for?', 'Answers in words'],
] as const;

/** What this computer needs, always shown first: what is there, what is not, and what to do about it. */
const SetupStep = ({setup, guide}: {setup: Setup; guide: () => void}) => (
  <>
    <h2>{!setup ? 'Checking this computer' : setup.ready ? 'This computer is ready' : TITLE[setup.ollama]}</h2>
    {!setup ? <p role="status">Looking for Ollama and the models…</p> : <>
      {setup.ready ? <p role="status">GenCanvas needs Ollama and two models. You have all three, so there is nothing to install.</p> : <SetupHelp setup={setup} />}
      <Checklist setup={setup} />
      <p className="caption">{setup.ready && 'Setting up another computer? '}<button className="text" onClick={guide}>See the install steps</button></p>
    </>}
  </>
);

function AddStep({docs, uploads}: {docs: Doc[]; uploads: Uploads}) {
  return (
    <>
      <h2>Add your documents</h2>
      <p>Reports, invoices, policies and contracts, as PDF, Markdown, text files or photos. They stay on this computer.</p>
      <div className="stand">
        <FilePicker uploads={uploads} className={docs.length ? 'secondary' : 'primary'} label="Add documents"><Icon name="plus" />{docs.length ? 'Add more documents' : 'Add documents'}</FilePicker>
        {uploads.jobs.slice(0, 2).map(j => <div className="reading" key={j.id}><span className="clip">{j.name}</span>{j.state === 'failed' ? <p className="error">{j.error}</p> : <Progress job={j} />}</div>)}
        {uploads.error && <p className="error" role="alert">{uploads.error}</p>}
        <p className="caption" role="status">{docs.length ? `${docs.length} ${docs.length === 1 ? 'document is' : 'documents are'} ready.` : 'You can also do this later.'}</p>
      </div>
    </>
  );
}

const AskStep = () => (
  <>
    <h2>Ask in your own words</h2>
    <p>{TOUCH ? 'Tap the orb, then New question.' : 'Just start typing.'} The answer takes the shape that suits the question.</p>
    <ul className="stand examples">{EXAMPLES.map(([icon, q, what]) => <li key={q}><Icon name={icon} /><span>{q}<small>{what}</small></span></li>)}</ul>
  </>
);

const CheckStep = () => (
  <>
    <h2>Check where it came from</h2>
    <p>Charts use the figures printed in your files. Open “Show passages” under an answer to read the sentence it rests on.</p>
    <figure className="stand sample">
      <figcaption>Example answer</figcaption>
      <svg viewBox="0 0 240 70" role="img" aria-label="A small bar chart">{[30, 44, 38, 60].map((v, i) => <rect key={i} x={14 + i * 58} y={66 - v} width="38" height={v} rx="3" />)}<path d="M4 66.500h232" /></svg>
      <p className="quote">Costs rose in spring. <mark>Repairs made up most of the increase.</mark></p>
      <small>report.pdf, page 4</small>
    </figure>
  </>
);

/** Four steps for a first visit. Adding files works right here. */
export function Welcome({docs, uploads, setup, guide, close, tour}: {docs: Doc[]; uploads: Uploads; setup: Setup; guide: () => void; close: () => void; tour: () => void}) {
  const [step, setStep] = useState(0);
  const leave = (then: () => void) => { seen(); then(); };
  const box = useDialog(() => leave(close));
  const title = useRef<HTMLDivElement>(null);
  useEffect(() => { title.current?.focus(); }, [step]);
  const ready = step ? docs.length > 0 || uploads.active > 0 : !!setup?.ready;
  return (
    <dialog ref={box} className="modal welcome" aria-label="Getting started">
      <div className="modal-body">
        <p className="caption">Step {step + 1} of 4</p>
        <div className="step" key={step} ref={title} tabIndex={-1}>{step === 0 ? <SetupStep setup={setup} guide={() => leave(guide)} /> : step === 1 ? <AddStep docs={docs} uploads={uploads} /> : step === 2 ? <AskStep /> : <CheckStep />}</div>
        <footer>
          {step === 0 ? <button onClick={() => leave(close)}>Skip</button> : <button onClick={() => setStep(step - 1)}>Back</button>}
          <span />
          {step < 3
            ? <button className={step > 1 || ready ? 'primary' : 'secondary'} onClick={() => setStep(step + 1)}>Next</button>
            : <><button className="secondary" onClick={() => leave(close)}>Skip tour</button><button className="primary" onClick={() => leave(tour)}>Take the tour</button></>}
        </footer>
      </div>
    </dialog>
  );
}

/** `piece` lights that part of the ring, so the whole menu is explained where it really is. */
const STOPS: {at: 'mark' | 'ring'; piece?: Place; title: string; text: ReactNode}[] = [
  {at: 'mark', title: 'Everything starts here', text: TOUCH ? 'Tap the orb for the menu, then New question to ask.' : <>Point at the orb or press <kbd>{ALT}</kbd> for the menu. To ask, just start typing.</>},
  {at: 'ring', piece: 'add', title: 'Add documents', text: TOUCH ? 'The files your answers come from.' : <>The files your answers come from. <kbd>{ALT}</kbd> and <kbd>A</kbd> brings you here from anywhere, and every other piece has its own letter.</>},
  {at: 'ring', piece: 'history', title: 'History', text: TOUCH ? 'Every answer is kept, to open again.' : <>Every answer is kept. On the canvas, <kbd>←</kbd> and <kbd>→</kbd> move between them.</>},
  {at: 'ring', piece: 'metrics', title: 'Metrics', text: 'Parsing shows how well your files were read. Generated UI shows how many answers worked, and how fast.'},
  {at: 'ring', piece: 'settings', title: 'Settings', text: 'Choose dark mode, the model, and which agents can connect.'},
];

const GAP = 14, EDGE = 12;
/** Beside the part if there is room, otherwise below or above it, and always fully on the screen. */
function place(t: DOMRect, w: number, h: number) {
  const W = innerWidth, H = innerHeight;
  const keep = (v: number, size: number, max: number) => Math.max(EDGE, Math.min(v, max - size - EDGE));
  const x = keep(t.left + t.width / 2 - w / 2, w, W), y = keep(t.top + t.height / 2 - h / 2, h, H);
  if (t.left - GAP - w >= EDGE) return {left: t.left - GAP - w, top: y};
  if (t.right + GAP + w <= W - EDGE) return {left: t.right + GAP, top: y};
  if (t.bottom + GAP + h <= H - EDGE) return {left: x, top: t.bottom + GAP};
  return {left: x, top: keep(t.top - GAP - h, h, H)};
}

/** Points at the real parts of the page, one at a time. */
export function Tour({show, close}: {show: (piece?: Place) => void; close: () => void}) {
  const [n, setN] = useState(0);
  const [spot, setSpot] = useState<DOMRect>();
  const [at, setAt] = useState({left: EDGE, top: EDGE});
  const [glide, setGlide] = useState(false);  // the first card appears in place, later ones move there
  const turn = (to: number) => { setGlide(true); setN(to); };
  const box = useDialog(close);
  const card = useRef<HTMLDivElement>(null);
  const next = useRef<HTMLButtonElement>(null);
  const stop = STOPS[n], last = n === STOPS.length - 1;

  useLayoutEffect(() => {
    show(stop.piece);
    const measure = () => {
      const part = document.querySelector(`[data-tour="${stop.at}"]`);
      if (!part || !card.current) return;
      part.scrollIntoView({block: 'nearest'});
      const r = part.getBoundingClientRect();
      setSpot(r);
      setAt(place(r, card.current.offsetWidth, card.current.offsetHeight));
    };
    const soon = setTimeout(() => { measure(); next.current?.focus(); });  // the ring may only just have opened
    const late = () => { setTimeout(measure); setTimeout(measure, 300); };
    addEventListener('resize', late);
    return () => { clearTimeout(soon); removeEventListener('resize', late); };
  }, [n]);

  return (
    <dialog ref={box} className="tour" aria-label="Tour">
      {spot && stop.at === 'mark' && <div className="spot" aria-hidden="true" style={{left: spot.left - 5, top: spot.top - 5, width: spot.width + 10, height: spot.height + 10}} />}
      <div className={`tour-card ${glide ? 'glide' : ''}`} ref={card} style={{...at, opacity: spot ? 1 : 0}}>
        <div aria-live="polite"><h2>{stop.title}</h2><p>{stop.text}</p></div>
        <footer>
          <small>{n + 1} of {STOPS.length}</small>
          <span />
          {!last && <button onClick={close}>End tour</button>}
          {n > 0 && <button onClick={() => turn(n - 1)}>Back</button>}
          <button ref={next} className="primary" onClick={() => (last ? close() : turn(n + 1))}>{last ? 'Done' : 'Next'}</button>
        </footer>
      </div>
    </dialog>
  );
}
