import {CommonSchemas} from '@a2ui/web_core/v1_0';
import {useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode} from 'react';
import {z} from 'zod';
import {Dialog, useAction} from './actions';
import {Children, S, V, number, part, text, word, type Part} from './helpers';
import {Icon} from './icons';

const {Action, Child, ChildList, Checkable, DynamicBoolean, DynamicNumber} = CommonSchemas;
const checks = Checkable.shape;
const TONES = ['info', 'success', 'warning', 'danger'];
const tone = (v: unknown) => (TONES.includes(text(v)) ? `tone-${v}` : '');

// Layout

const Row = part('Row', {children: ChildList, gap: word, justify: word}, q => <div className={`a-row gap-${q.p.gap ?? 'md'} justify-${q.p.justify ?? 'start'}`}><Children {...q} /></div>);

const Grid = part('Grid', {children: ChildList, columns: z.number().optional()}, q => (
  <div className="a-grid" style={{'--n': Math.min(4, Math.max(1, number(q.p.columns) ?? 2))} as React.CSSProperties}><Children {...q} /></div>
));

const Card = part('Card', {children: ChildList, title: S.optional(), description: S.optional()}, q => (
  <section className="group">
    {(q.p.title || q.p.description) && <header>{q.p.title && <h3>{text(q.p.title)}</h3>}{q.p.description && <p className="caption">{text(q.p.description)}</p>}</header>}
    <div className="column"><Children {...q} /></div>
  </section>
));

function TabsView({p, child}: Part) {
  const tabs = (p.tabs ?? []) as {title: unknown; child: string}[];
  const [chosen, setChosen] = useState(0);
  const id = useId();
  const row = useRef<HTMLDivElement>(null);
  const at = Math.min(chosen, tabs.length - 1);
  function move(e: KeyboardEvent) {
    const to = {ArrowRight: (at + 1) % tabs.length, ArrowLeft: (at + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1}[e.key];
    if (to === undefined) return;
    e.preventDefault();
    setChosen(to);
    (row.current?.children[to] as HTMLElement).focus();
  }
  if (!tabs.length) return null;
  return (
    <div>
      <div className="tabs" role="tablist" ref={row} onKeyDown={move}>
        {tabs.map((t, i) => <button key={i} type="button" role="tab" id={`${id}t${i}`} aria-selected={i === at} aria-controls={`${id}p`} tabIndex={i === at ? 0 : -1} onClick={() => setChosen(i)}>{text(t.title)}</button>)}
      </div>
      <div className="tab-panel" role="tabpanel" id={`${id}p`} aria-labelledby={`${id}t${at}`} tabIndex={0} key={at}>{child(tabs[at].child)}</div>
    </div>
  );
}
const Tabs = part('Tabs', {tabs: z.array(z.object({title: S, child: Child}))}, q => <TabsView {...q} />);

/** The browser's own dialog keeps the focus inside, closes on Escape and gives the focus back to the trigger. */
function ModalView({p, child}: Part) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    const d = box.current;
    if (!open || !d) return;
    const title = d.querySelector('h2, h3');
    if (title) { title.id ||= id; d.setAttribute('aria-labelledby', title.id); } else d.setAttribute('aria-label', trigger.current?.textContent ?? 'Dialog');
    d.showModal();
    return () => d.close();
  }, [open, id]);
  // Pressed again before the browser has reported the last closing: the dialog is still here, so show it.
  const show = () => { setOpen(true); if (box.current && !box.current.open) box.current.showModal(); };
  return (
    <>
      <div ref={trigger}><Dialog.Provider value={{open: show}}>{child(p.trigger)}</Dialog.Provider></div>
      {open && (
        <dialog ref={box} className="modal" onClose={() => { if (!box.current?.open) setOpen(false); }} onClick={e => { if (e.target === box.current) box.current.close(); }}>
          <div className="modal-body">
            <Dialog.Provider value={{close: () => box.current?.close()}}>{child(p.content)}</Dialog.Provider>
            <button type="button" className="icon" aria-label="Close" onClick={() => box.current?.close()}><Icon name="close" /></button>
          </div>
        </dialog>
      )}
    </>
  );
}
const Modal = part('Modal', {trigger: Child, content: Child}, q => <ModalView {...q} />);

// Content

/** Only pictures from this app or written into the message: an answer must never make the page call another computer. */
function localPicture(url: string): string | undefined {
  if (/^data:image\//i.test(url)) return url;
  try {
    const u = new URL(url, location.origin);
    return /^https?:$/.test(u.protocol) && u.origin === location.origin ? u.href : undefined;
  } catch { return undefined; }
}
function Picture({p}: Part) {
  const url = text(p.url).trim(), alt = text(p.alt).trim();
  const src = url ? localPicture(url) : undefined;
  const [seen, setSeen] = useState<{src?: string; ok: boolean}>();
  const now = seen?.src === src ? seen : undefined;
  const why = !url ? 'No picture to show.' : !alt ? 'This picture has no description, so it is not shown.' : !src ? 'Only pictures kept on this computer are shown.' : now?.ok === false ? 'The picture could not be loaded.' : '';
  const shape = `picture ratio-${p.ratio ?? 'wide'}`;
  if (why) return <div className={`${shape} no-picture`}>{alt && <p>{alt}</p>}<p className="caption">{why}</p></div>;
  return <div className={shape} aria-busy={!now}><img key={src} src={src} alt={alt} onLoad={() => setSeen({src, ok: true})} onError={() => setSeen({src, ok: false})} /></div>;
}
const Image = part('Image', {url: S, alt: S, ratio: word}, q => <Picture {...q} />);

const Badge = part('Badge', {text: S, tone: word}, ({p}) => (p.text ? <span className={`badge ${tone(p.tone)}`}>{text(p.text)}</span> : null));

function Entry({p, raw}: Part) {
  const {run} = useAction(p.action, raw.action);
  const body = <><span className="two"><strong>{text(p.title)}</strong>{p.description && <small>{text(p.description)}</small>}</span>{p.meta && <span className="meta">{text(p.meta)}</span>}</>;
  // With nothing to do on press it is plain text, not a button that does nothing.
  return run ? <button type="button" className="entry" onClick={run}>{body}<Icon name="next" /></button> : <div className="entry">{body}</div>;
}
const ListItem = part('ListItem', {title: S, description: S.optional(), meta: S.optional(), action: Action.optional()}, q => <Entry {...q} />);

function Bar({p}: Part) {
  const id = useId();
  const known = number(p.value);
  const share = known === undefined ? undefined : Math.min(100, Math.max(0, known));
  return (
    <div className="progress share">
      <p><span id={id}>{text(p.label)}</span><strong>{share === undefined ? 'Not known yet' : `${Math.round(share * 10) / 10}%`}</strong></p>
      <div role="progressbar" aria-labelledby={id} aria-valuemin={0} aria-valuemax={100} aria-valuenow={share} aria-valuetext={share === undefined ? 'Not known yet' : undefined}><i style={{transform: `scaleX(${(share ?? 0) / 100})`}} /></div>
    </div>
  );
}
const Progress = part('Progress', {label: S, value: DynamicNumber}, q => <Bar {...q} />);

const Steps = part('Steps', {items: V, current: z.number()}, ({p}) => {
  const items = Array.isArray(p.items) ? p.items : [];
  const at = number(p.current) ?? 0;
  if (!items.length) return <p className="caption">No stages to show.</p>;
  return (
    <ol className="steps">{items.map((s, i) => {
      const state = i < at ? 'Done' : i === at ? 'Now' : 'To come';
      return <li key={i} className={state.toLowerCase().replace(' ', '-')} aria-current={i === at ? 'step' : undefined}><span className="mark" aria-hidden="true">{i < at && <Icon name="check" />}</span><span>{text(s)}</span><small>{state}</small></li>;
    })}</ol>
  );
});

// Buttons and forms

function ButtonView({p, raw}: Part) {
  const id = useId();
  const {run, why} = useAction(p.action, raw.action);
  const unmet = p.isValid === false ? text(p.validationErrors?.[0]) : '';
  const note = why || unmet;
  const look = ({primary: 'primary', danger: 'danger', link: 'as-link'} as Record<string, string>)[p.variant] ?? 'secondary';
  return (
    <div className="press">
      <button type="button" className={look} disabled={!run || p.isValid === false} aria-describedby={note ? id : undefined} onClick={run}>{text(p.label)}</button>
      {note && <small id={id}>{note}</small>}
    </div>
  );
}
const Button = part('Button', {...checks, label: S, action: Action, variant: word}, q => <ButtonView {...q} />);

/** A field can be changed only when its value lives in the data model. The message appears once someone has been in the field. */
function useField({p, raw}: Part) {
  const id = useId();
  const [touched, setTouched] = useState(false);
  const fixed = typeof raw.value?.['@path'] !== 'string';
  const error = touched && p.isValid === false ? text(p.validationErrors?.[0]) || 'Check this value.' : '';
  const note = error || (fixed ? 'This cannot be changed here.' : '');
  return {
    fixed, touch: () => setTouched(true),
    set: (v: unknown) => p.setValue?.(v),
    input: {id, disabled: fixed, 'aria-invalid': error ? true : undefined, 'aria-describedby': note ? `${id}n` : undefined},
    note: note ? <p id={`${id}n`} className={error ? 'error' : 'caption'}>{note}</p> : null,
  };
}
const Labelled = ({id, label, children, note}: {id: string; label: unknown; children: ReactNode; note: ReactNode}) => <div className="field"><label htmlFor={id}>{text(label)}</label>{children}{note}</div>;

function TextInput(q: Part) {
  const {p} = q;
  const f = useField(q);
  const kind = ['email', 'number', 'password'].includes(p.type) ? p.type : 'text';
  const common = {...f.input, value: text(p.value), placeholder: text(p.placeholder), autoComplete: 'off', onBlur: f.touch, onChange: (e: {target: {value: string}}) => f.set(e.target.value)};
  return <Labelled id={f.input.id} label={p.label} note={f.note}>{p.type === 'multiline' ? <textarea rows={3} {...common} /> : <input type={kind} step={kind === 'number' ? 'any' : undefined} {...common} />}</Labelled>;
}
const TextField = part('TextField', {...checks, label: S, value: S, type: word, placeholder: S.optional()}, q => <TextInput {...q} />);

function Choices(q: Part) {
  const {p} = q;
  const f = useField(q);
  const options = (p.options ?? []) as {label: unknown; value: string}[];
  const value = text(p.value);
  if (p.style === 'radio' || p.style === 'chips') return (
    <fieldset className={`field ${p.style}`} disabled={f.fixed} aria-describedby={f.input['aria-describedby']} onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) f.touch(); }}>
      <legend>{text(p.label)}</legend>
      <div>{options.map(o => <label key={o.value}><input type="radio" name={f.input.id} value={o.value} checked={o.value === value} onChange={() => f.set(o.value)} />{text(o.label)}</label>)}</div>
      {!options.length && <p className="caption">No choices to show.</p>}
      {f.note}
    </fieldset>
  );
  const known = options.some(o => o.value === value);
  return (
    <Labelled id={f.input.id} label={p.label} note={f.note}>
      <select {...f.input} disabled={f.fixed || !options.length} value={known ? value : ''} onBlur={f.touch} onChange={e => f.set(e.target.value)}>
        {!known && <option value="" disabled>{options.length ? 'Choose one' : 'No choices to show'}</option>}
        {options.map(o => <option key={o.value} value={o.value}>{text(o.label)}</option>)}
      </select>
    </Labelled>
  );
}
const Select = part('Select', {...checks, label: S, options: z.array(z.object({label: S, value: z.string()})), value: S, style: word}, q => <Choices {...q} />);

function Tick(q: Part) {
  const {p} = q;
  const f = useField(q);
  return <div className="field"><label className="choice"><input type="checkbox" {...f.input} checked={p.value === true} onBlur={f.touch} onChange={e => { f.touch(); f.set(e.target.checked); }} /><span>{text(p.label)}</span></label>{f.note}</div>;
}
const CheckBox = part('CheckBox', {...checks, label: S, value: DynamicBoolean}, q => <Tick {...q} />);

function Flip(q: Part) {
  const {p} = q;
  const f = useField(q);
  const about = `${f.input.id}d`;
  return (
    <div className="field">
      <div className="choice flip">
        <span><label htmlFor={f.input.id}><strong>{text(p.label)}</strong></label>{p.description && <small id={about}>{text(p.description)}</small>}</span>
        <input type="checkbox" role="switch" {...f.input} aria-describedby={[p.description && about, f.input['aria-describedby']].filter(Boolean).join(' ') || undefined} checked={p.value === true} onChange={e => f.set(e.target.checked)} />
      </div>
      {f.note}
    </div>
  );
}
const Switch = part('Switch', {label: S, value: DynamicBoolean, description: S.optional()}, q => <Flip {...q} />);

function Range(q: Part) {
  const {p} = q;
  const f = useField(q);
  const min = number(p.min) ?? 0, max = number(p.max) ?? 100;
  const value = number(p.value);
  const whole = Number.isInteger(min) && Number.isInteger(max) && max - min >= 10;
  return (
    <div className="field">
      <div className="ends"><label htmlFor={f.input.id}>{text(p.label)}</label><output htmlFor={f.input.id}>{value ?? 'Not set'}</output></div>
      <input type="range" {...f.input} min={min} max={max} step={whole ? 1 : (max - min) / 100 || 1} value={value ?? min} aria-valuetext={value === undefined ? 'Not set' : undefined} onChange={e => { f.touch(); f.set(Number(e.target.value)); }} />
      <div className="ends" aria-hidden="true"><small>{min}</small><small>{max}</small></div>
      {f.note}
    </div>
  );
}
const Slider = part('Slider', {...checks, label: S, value: DynamicNumber, min: z.number(), max: z.number()}, q => <Range {...q} />);

/** The browser's own picker. It wants exactly this many characters of an ISO 8601 value. */
const PICKERS = {date: ['date', 10], time: ['time', 5], datetime: ['datetime-local', 16]} as const;
function When(q: Part) {
  const {p} = q;
  const f = useField(q);
  const [type, length] = PICKERS[p.mode as keyof typeof PICKERS] ?? PICKERS.date;
  return <Labelled id={f.input.id} label={p.label} note={f.note}><input type={type} {...f.input} value={text(p.value).slice(0, length)} onBlur={f.touch} onChange={e => f.set(e.target.value)} /></Labelled>;
}
const DatePicker = part('DatePicker', {...checks, label: S, value: S, mode: word}, q => <When {...q} />);

export const controls = [Row, Grid, Card, Tabs, Modal, Image, Badge, Button, TextField, Select, CheckBox, Switch, Slider, DatePicker, ListItem, Progress, Steps];
