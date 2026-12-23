import {useEffect, useRef} from 'react';

/** The mark of GenCanvas: four layers stacked into an orb. One shape, and what it is doing decides how it moves.
 *  idle: sways a little and leans towards the mouse. listening: stands up, and each layer widens with the voice.
 *  thinking: turns over. asleep: the layers lie down, because answers cannot be made yet. */
export type Mood = 'idle' | 'listening' | 'thinking' | 'asleep';

const LAYERS = [-.72, -.25, .25, .72], R = 42, C = 50;
const REST = {pitch: .42, roll: .3};
type Pose = {pitch: number; roll: number; tall: number; fade: number; wide: number[]};
const STILL: Pose = {...REST, tall: 1, fade: 1, wide: [1, 1, 1, 1]};

/** The four ellipses, the farthest first. The axis of the stack is a direction in space, so tilting and turning are real. */
export function layers(p: Pose) {
  const axis = [Math.sin(p.roll), -Math.cos(p.pitch) * Math.cos(p.roll), Math.sin(p.pitch) * Math.cos(p.roll)];
  const depth = Math.abs(axis[2]) || 1e-6, turn = Math.atan2(axis[1], axis[0]) * 180 / Math.PI + 90;
  return LAYERS.map((h, i) => {
    const rx = R * Math.sqrt(1 - h * h) * p.wide[i], near = h * axis[2] / depth, up = h * p.tall * R;
    return {near, cx: C + up * axis[0], cy: C + up * axis[1], rx, ry: Math.max(rx * depth, 1.2), turn, seen: (.45 + .275 * (near + 1)) * p.fade};
  }).sort((a, b) => a.near - b.near);
}
const attributes = (l: ReturnType<typeof layers>[number]) => ({cx: l.cx.toFixed(2), cy: l.cy.toFixed(2), rx: l.rx.toFixed(2), ry: l.ry.toFixed(2), transform: `rotate(${l.turn.toFixed(2)} ${l.cx.toFixed(2)} ${l.cy.toFixed(2)})`, 'fill-opacity': l.seen.toFixed(3)});

type Props = {mood?: Mood; level?: () => number; follow?: boolean; lean?: number};
/** `level` is how loud the voice is, 0 to 1. `lean` tips it towards a direction in degrees, clockwise from the top. Without a mood it stands still. */
export function Orb({mood, level, follow, lean}: Props) {
  const svg = useRef<SVGSVGElement>(null);
  const now = useRef({mood, level, follow, lean});
  now.current = {mood, level, follow, lean};
  const live = !!mood;

  useEffect(() => {
    if (!live) return;
    const calm = matchMedia('(prefers-reduced-motion: reduce)');
    const p: Pose = {...STILL, wide: [...STILL.wide]};
    const mouse = {x: 0, y: 0};
    let frame = 0, last = performance.now(), drawn = 0, loud = 0;
    const move = (e: PointerEvent) => {
      if (!now.current.follow || !svg.current || e.pointerType === 'touch') return;
      const b = svg.current.getBoundingClientRect(), x = e.clientX - b.left - b.width / 2, y = e.clientY - b.top - b.height / 2, far = Math.hypot(x, y) || 1;
      const pull = Math.min(far / 260, 1);
      mouse.x = x / far * pull; mouse.y = y / far * pull;
    };
    const draw = (t: number) => {
      frame = requestAnimationFrame(draw);
      const {mood, level, lean} = now.current, quiet = calm.matches;
      if (t - drawn < (mood === 'idle' ? 30 : 0)) return;  // a slow sway needs fewer frames
      drawn = t;
      const dt = Math.min((t - last) / 1000, .1), s = t / 1000;
      last = t;
      const ease = quiet ? 1 : 1 - Math.exp(-dt * 7), to = (a: number, b: number) => a + (b - a) * ease;
      const heard = level?.() ?? 0;
      loud += (heard - loud) * (quiet ? 1 : 1 - Math.exp(-dt * (heard > loud ? 24 : 9)));  // quick to rise, slower to fall

      if (mood === 'thinking' && !quiet) { p.pitch += dt * 2.4; p.roll = to(p.roll, .45 * Math.sin(s * .9)); }
      else {
        let pitch = mood === 'listening' ? .3 : mood === 'asleep' ? .3 : REST.pitch, roll = mood === 'idle' ? REST.roll : 0;
        if (lean !== undefined) { pitch = .5 + .32 * Math.cos(lean * Math.PI / 180); roll = .45 * Math.sin(lean * Math.PI / 180); }
        else if (mood === 'idle' && !quiet) { pitch += .05 * Math.sin(s * .8) - mouse.y * .3; roll += .06 * Math.sin(s * .55) + mouse.x * .35; }
        p.pitch = to(p.pitch, pitch + Math.round((p.pitch - pitch) / Math.PI) * Math.PI);  // half a turn looks the same, so it settles the short way
        p.roll = to(p.roll, roll);
      }
      p.tall = to(p.tall, mood === 'asleep' ? .5 : mood === 'listening' ? 1.05 : 1);
      p.fade = to(p.fade, mood === 'asleep' ? .55 : 1);
      p.wide = p.wide.map((w, i) => to(w, mood !== 'listening' ? 1 : quiet ? .85 : .72 + .05 * Math.sin(s * 3 + i * 1.3) + loud * (.34 + .16 * Math.sin(s * 11 + i * 2.1))));
      layers(p).forEach((l, i) => { const e = svg.current?.children[i]; if (e) for (const [k, v] of Object.entries(attributes(l))) e.setAttribute(k, v); });
    };
    frame = requestAnimationFrame(draw);
    addEventListener('pointermove', move);
    return () => { cancelAnimationFrame(frame); removeEventListener('pointermove', move); };
  }, [live]);

  return <svg ref={svg} className="orb" viewBox="0 0 100 100" aria-hidden="true">{layers(STILL).map((l, i) => { const {'fill-opacity': fillOpacity, ...a} = attributes(l); return <ellipse key={i} {...a} fillOpacity={fillOpacity} />; })}</svg>;
}
