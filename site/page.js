document.documentElement.classList.add('js');
for (const a of document.querySelectorAll('[data-link]')) {
  const to = LINKS[a.dataset.link];
  if (to) { a.href = to; a.hidden = false; }
}
for (const e of document.querySelectorAll('[data-with]')) e.hidden = !LINKS[e.dataset.with];
document.querySelector('[data-links]').hidden = !Object.values(LINKS).some(Boolean);

// The launch film plays once, without sound, when most of it is on screen. Not if the visitor asked for less motion.
const moving = matchMedia('(prefers-reduced-motion: no-preference)').matches, film = document.querySelector('#film');
if (moving) new IntersectionObserver(([e], io) => { if (e.isIntersecting) { io.disconnect(); film.play().catch(() => {}); } }, {threshold: .6}).observe(film);

// Pick a question, see its answer.
const picks = [...document.querySelectorAll('.questions button')];
const show = b => {
  for (const x of picks) {
    x.setAttribute('aria-pressed', x === b);
    document.getElementById(x.getAttribute('aria-controls')).classList.toggle('on', x === b);
  }
};
for (const b of picks) b.addEventListener('click', () => show(b));
show(picks[0]);

// The ring. The mouse only has to be in a piece's direction, as in the app. Arrow keys move round it.
const ring = document.querySelector('.ring'), pieces = [...ring.querySelectorAll('.pieces path')], names = [...ring.querySelectorAll('button:not(.play)')];
const mid = ring.querySelector('.mid'), layers = [...mid.querySelectorAll('.orb g')], title = mid.querySelector('strong'), about = mid.querySelector('span'), rest = [title.textContent, about.textContent];
[pieces, names, layers].forEach(list => list.forEach((e, n) => e.style.setProperty('--n', n)));
const light = n => {
  names.forEach((b, i) => { b.classList.toggle('lit', i === n); pieces[i].classList.toggle('lit', i === n); });
  title.textContent = n < 0 ? rest[0] : names[n].textContent;
  about.textContent = n < 0 ? rest[1] : names[n].dataset.about;
  // The orb leans to the lit piece, its top layer furthest
  layers.forEach((g, i) => { const by = n < 0 ? 0 : (i + 1) * .42; g.style.transform = `translate(${Math.sin(n * Math.PI / 4) * by}px, ${-Math.cos(n * Math.PI / 4) * by * .6}px)`; });
};

// One lap by itself each time the ring comes into view. Pointing at it, focusing it or the button stops the lap.
const play = ring.querySelector('.play');
let lap = 0;
const stop = () => { clearTimeout(lap); lap = 0; play.setAttribute('aria-label', 'Play the animation'); play.querySelector('path').setAttribute('d', 'M9 6l9 6-9 6z'); mid.setAttribute('aria-live', 'polite'); };
const start = (wait = 300) => {
  stop(); mid.removeAttribute('aria-live');  // a screen reader should not read out the lap
  play.setAttribute('aria-label', 'Pause the animation'); play.querySelector('path').setAttribute('d', 'M9 6v12M15 6v12');
  let n = 0;
  const step = () => { light(n < 8 ? n : -1); if (n++ < 8) lap = setTimeout(step, 1300); else stop(); };
  lap = setTimeout(step, wait);
};
if (moving) {
  play.hidden = false;
  play.addEventListener('click', () => lap ? stop() : start());
  new IntersectionObserver(([e]) => {
    if (e.isIntersecting) { light(-1); ring.classList.add('unfold'); start(1500); } else { stop(); ring.classList.remove('unfold'); }
  }, {threshold: .35}).observe(ring);
}
ring.addEventListener('pointermove', e => {
  if (e.pointerType === 'touch' || e.target.closest('.play')) return;
  const b = ring.getBoundingClientRect(), x = e.clientX - b.left - b.width / 2, y = e.clientY - b.top - b.height / 2, far = Math.hypot(x, y) / b.width;
  if (far > .5) return;
  if (lap) stop();
  light(far < .245 ? -1 : Math.round((Math.atan2(x, -y) * 180 / Math.PI + 360) % 360 / 45) % 8);
});
ring.addEventListener('pointerleave', e => { if (e.pointerType !== 'touch' && !lap) light(-1); });
ring.addEventListener('focusout', e => { if (!lap && !ring.contains(e.relatedTarget)) light(-1); });
names.forEach((b, i) => {
  b.tabIndex = i ? -1 : 0;
  b.addEventListener('focus', () => { stop(); names.forEach(x => { x.tabIndex = x === b ? 0 : -1; }); light(i); });
  b.addEventListener('click', () => { stop(); light(i); });
  b.addEventListener('keydown', e => {
    const turn = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
    if (turn) { e.preventDefault(); names[(i + turn + 8) % 8].focus(); }
  });
});

// The orb's four layers trail behind the mouse, stack up when it rests, then fade.
// Only for a real mouse, not if the visitor asked for less motion, and not over the ring or a video.
if (moving && matchMedia('(hover: hover) and (pointer: fine)').matches) {
  const LAYERS = [[1.5, -4.4, 7.2, .3], [.5, -1.4, 10, .22], [-.5, 1.7, 10, .16], [-1.5, 4.6, 7.2, .12]];  // resting x and y, half width, how closely it follows
  const box = document.createElement('div');
  box.className = 'trail'; box.setAttribute('aria-hidden', 'true');
  const layers = LAYERS.map(([dx, dy, w, pull], i) => {
    const el = document.createElement('i');
    el.style.cssText = `width:${w * 2}px;opacity:${1 - i * .15}`;
    return box.appendChild(el), {el, dx: dx * 1.6, dy: dy * 1.6, w, pull, x: 0, y: 0};
  });
  document.body.append(box);
  let mouse, frame = 0, last = 0, idle;
  const draw = now => {
    const steps = Math.min(4, (now - last) / 16.7 || 1); last = now;
    let far = 0;
    for (const l of layers) {
      const x = mouse.x + 20 + l.dx - l.x, y = mouse.y + 24 + l.dy - l.y, part = 1 - (1 - l.pull) ** steps;
      l.x += x * part; l.y += y * part; far = Math.max(far, Math.abs(x), Math.abs(y));
      l.el.style.transform = `translate(${l.x - l.w}px, ${l.y - 2.4}px) rotate(18.7deg)`;
    }
    frame = far > .1 ? requestAnimationFrame(draw) : 0;
  };
  const hide = () => box.classList.remove('on');
  document.addEventListener('pointermove', e => {
    if (e.pointerType !== 'mouse') return;
    if (e.target.closest('.ring, video')) return hide();
    mouse = {x: e.clientX, y: e.clientY};
    if (!box.classList.contains('on') && getComputedStyle(box).opacity === '0') for (const l of layers) { l.x = mouse.x + 20 + l.dx; l.y = mouse.y + 24 + l.dy; }
    box.classList.add('on');
    if (!frame) { last = performance.now(); frame = requestAnimationFrame(draw); }
    clearTimeout(idle); idle = setTimeout(hide, 900);
  }, {passive: true});
  document.documentElement.addEventListener('pointerleave', hide);
  addEventListener('scroll', hide, {passive: true});
}
