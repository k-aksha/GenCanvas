import {useEffect, useRef, useState, type MouseEvent, type MutableRefObject, type PointerEvent} from 'react';
import type {Place} from './commands';
import {Icon} from './icons';
import {TOUCH} from './keys';
import {Orb, type Mood} from './orb';

type Item = {id: Place; name: string; icon: Parameters<typeof Icon>[0]['name']; key: string; about: string};
/** Clockwise from the top. `key` picks it while the ring is open, or together with Alt. */
export const ITEMS: Item[] = [
  {id: 'new', name: 'New question', icon: 'chat', key: 'N', about: 'Start with an empty canvas'},
  {id: 'add', name: 'Add documents', icon: 'plus', key: 'A', about: 'PDF, Markdown or text files'},
  {id: 'documents', name: 'Knowledge base', icon: 'file', key: 'K', about: 'The files your answers come from'},
  {id: 'history', name: 'History', icon: 'history', key: 'H', about: 'Every answer, to open again'},
  {id: 'metrics', name: 'Metrics', icon: 'chart', key: 'M', about: 'How well files were read and answers made'},
  {id: 'docs', name: 'Docs', icon: 'book', key: 'D', about: 'Guides for using GenCanvas'},
  {id: 'settings', name: 'Settings', icon: 'settings', key: 'S', about: 'Dark mode, the model and agents'},
  {id: 'start', name: 'Getting started', icon: 'compass', key: 'G', about: 'A short introduction'},
];

const SIZE = 480, OUT = 236, IN = 118, GAP = 3, STEP = 360 / ITEMS.length;
const at = (r: number, deg: number) => [SIZE / 2 + r * Math.sin(deg * Math.PI / 180), SIZE / 2 - r * Math.cos(deg * Math.PI / 180)];
/** One piece of the ring. The gap beside it is as wide inside as outside. */
function piece(i: number) {
  const a = i * STEP - STEP / 2, b = a + STEP, slim = (r: number) => (GAP / 2 / r) * 180 / Math.PI;
  const [x1, y1] = at(OUT, a + slim(OUT)), [x2, y2] = at(OUT, b - slim(OUT)), [x3, y3] = at(IN, b - slim(IN)), [x4, y4] = at(IN, a + slim(IN));
  return `M${x1} ${y1}A${OUT} ${OUT} 0 0 1 ${x2} ${y2}L${x3} ${y3}A${IN} ${IN} 0 0 0 ${x4} ${y4}Z`;
}

/** How it was opened decides how it closes: `hover` when the mouse leaves, `hold` when Alt is let go over a piece. */
export type Opened = 'hover' | 'hold' | 'key';

type Props = {opened: Opened; close: () => void; pick: (p: Place) => void; talk?: () => void; point: MutableRefObject<Place | undefined>; shown?: Place; hearing?: string; mood: Mood; level: () => number};
/** `point` tells the page which piece is lit. `shown` lights one from outside, for the tour, and then nothing can be pressed. */
export function Ring({opened, close, pick, talk, point, shown, hearing, mood, level}: Props) {
  const [lit, setLit] = useState<number>();
  const disc = useRef<HTMLDivElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);
  const leaving = useRef<number>(undefined);
  const now = shown ? ITEMS.findIndex(i => i.id === shown) : lit;
  point.current = now === undefined ? undefined : ITEMS[now].id;

  useEffect(() => {
    if (shown) return;
    const before = document.activeElement as HTMLElement | null;
    disc.current?.focus();
    return () => { clearTimeout(leaving.current); point.current = undefined; if (before?.isConnected) before.focus(); };
  }, [!shown]);

  useEffect(() => {
    if (shown) return;
    const key = (e: KeyboardEvent) => {
      const turn = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
      const letter = ITEMS.find(i => e.code === `Key${i.key}`);
      if (turn) { const to = lit === undefined ? (turn > 0 ? 0 : ITEMS.length - 1) : (lit + turn + ITEMS.length) % ITEMS.length; setLit(to); items.current[to]?.focus(); }
      else if (e.key === 'Escape') close();
      else if (letter && !e.ctrlKey && !e.metaKey) pick(letter.id);
      else if (e.key === ' ' && talk && lit === undefined) talk();
      else return;
      e.preventDefault(); e.stopPropagation();
    };
    addEventListener('keydown', key, true);
    return () => removeEventListener('keydown', key, true);
  });

  /** Direction is enough: like the ring in a game, the mouse does not have to be on the piece while Alt is held. */
  function where(e: PointerEvent | MouseEvent) {
    const b = disc.current!.getBoundingClientRect(), x = e.clientX - b.left - b.width / 2, y = e.clientY - b.top - b.height / 2;
    const far = Math.hypot(x, y) / (b.width / SIZE);
    return {hub: far < IN, off: far > OUT + 6, index: Math.round(((Math.atan2(x, -y) * 180 / Math.PI + 360) % 360) / STEP) % ITEMS.length};
  }
  function move(e: PointerEvent) {
    if (shown || e.pointerType === 'touch') return;
    const w = where(e);
    setLit(w.hub || (w.off && opened !== 'hold') ? undefined : w.index);
    clearTimeout(leaving.current);
    if (w.off && opened === 'hover') leaving.current = window.setTimeout(close, 280);
  }
  function press(e: MouseEvent) {
    if (shown || (e.target as HTMLElement).closest('button')) return;  // its own click
    const w = where(e);
    if (w.off) close(); else if (!w.hub) pick(ITEMS[w.index].id);
  }
  const item = now === undefined ? undefined : ITEMS[now];
  return (
    <div className="ring-room" onPointerMove={move} onClick={press}>
      <div className="ring" ref={disc} role="menu" aria-label="Menu" tabIndex={-1} data-tour="ring">
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} aria-hidden="true">{ITEMS.map((i, n) => <path key={i.id} d={piece(n)} className={n === now ? 'lit' : ''} style={{animationDelay: `${n * 16}ms`}} />)}</svg>
        {ITEMS.map((i, n) => {
          const [x, y] = at((OUT + IN) / 2 + 2, n * STEP);
          return (
            <button key={i.id} ref={b => { items.current[n] = b; }} role="menuitem" aria-keyshortcuts={`Alt+${i.key}`} aria-description={i.about} className={n === now ? 'lit' : ''} tabIndex={shown ? -1 : 0}
              style={{left: `${x / SIZE * 100}%`, top: `${y / SIZE * 100}%`}} onFocus={() => setLit(n)} onClick={() => !shown && pick(i.id)}>
              <Icon name={i.icon} /><span>{i.name}</span>
            </button>
          );
        })}
        <button className="hub" role="menuitem" disabled={!!shown || !talk} onClick={talk} onFocus={() => setLit(undefined)} aria-label={talk ? 'Talk' : 'GenCanvas'}>
          {!item && talk && !hearing ? <Icon name="mic" /> : <Orb mood={mood} level={level} lean={item && now !== undefined ? now * STEP : undefined} />}
          <strong>{item?.name ?? (hearing ? 'Listening' : talk ? 'Talk' : 'Choose one')}</strong>
          <small>{item ? <>{item.about} {!TOUCH && <kbd>{item.key}</kbd>}</> : hearing ? hearing : talk ? <>Ask, or say what to open {!TOUCH && <kbd>Space</kbd>}</> : 'Point, or press a letter'}</small>
        </button>
      </div>
    </div>
  );
}

/** Alt, like the shoulder button of a controller. Tap it to open or close the ring. Hold it, point, and let go to choose. */
export function useAlt({open, isOpen, close, choose}: {open: (how: Opened) => void; isOpen: boolean; close: () => void; choose: () => boolean}) {
  const v = useRef({open, isOpen, close, choose});
  v.current = {open, isOpen, close, choose};
  useEffect(() => {
    let alone = false, held = false, wait = 0;
    const down = (e: KeyboardEvent) => {
      if (e.key !== 'Alt') {
        const letter = e.altKey && !held && !v.current.isOpen && !e.ctrlKey && !e.metaKey && ITEMS.find(i => e.code === `Key${i.key}`);
        if (letter && !document.querySelector('dialog[open]')) { e.preventDefault(); dispatchEvent(new CustomEvent('gencanvas:open', {detail: letter.id})); }
        alone = false; clearTimeout(wait);
        return;
      }
      if (document.querySelector('dialog[open]') || e.ctrlKey || e.metaKey || e.shiftKey) return;
      e.preventDefault();  // on Windows it would go to the browser's own menu
      if (e.repeat) return;
      alone = true; held = false;
      if (!v.current.isOpen) wait = window.setTimeout(() => { held = true; v.current.open('hold'); }, 180);
    };
    const up = (e: KeyboardEvent) => {
      if (e.key !== 'Alt') return;
      if (held || alone) e.preventDefault();  // Firefox opens its menu bar when the key comes up
      clearTimeout(wait);
      if (held) { if (v.current.isOpen) v.current.choose(); }
      else if (alone) { if (v.current.isOpen) v.current.close(); else v.current.open('key'); }
      alone = held = false;
    };
    const lost = () => { clearTimeout(wait); alone = held = false; };
    addEventListener('keydown', down); addEventListener('keyup', up); addEventListener('blur', lost);
    return () => { removeEventListener('keydown', down); removeEventListener('keyup', up); removeEventListener('blur', lost); lost(); };
  }, []);
}
