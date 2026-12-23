import {useEffect, useRef, useState} from 'react';

/** Speech to text, only where the browser does it on this computer. The usual kind sends the sound to a company, so it is never used. */
const LANG = 'en-US';
type Ready = 'available' | 'downloadable' | 'downloading' | 'unavailable';
type Recogniser = {
  lang: string; continuous: boolean; interimResults: boolean; processLocally: boolean;
  onresult: (e: {resultIndex: number; results: ArrayLike<ArrayLike<{transcript: string}> & {isFinal: boolean}>}) => void;
  onaudiostart: () => void; onerror: (e: {error: string}) => void; onend: () => void; start: () => void; abort: () => void;
};
type Speech = {new (): Recogniser; available?: (o: {langs: string[]; processLocally: boolean}) => Promise<Ready>; install?: (o: {langs: string[]; processLocally: boolean}) => Promise<boolean>};
const speech = () => { const w = window as unknown as {SpeechRecognition?: Speech; webkitSpeechRecognition?: Speech}; return w.SpeechRecognition ?? w.webkitSpeechRecognition; };
const WANT = {langs: [LANG], processLocally: true};

const WHY: Record<string, string> = {
  'not-allowed': 'The microphone is blocked. Allow it for this page in the browser, then try again.',
  'service-not-allowed': 'The browser did not allow speech on this computer.',
  'audio-capture': 'No microphone was found.',
  'language-not-supported': 'The browser has no English speech pack yet.',
};

/** How loud the microphone is, 0 to 1, measured here and never recorded. Spoken words count too, in case it cannot be measured. */
class Meter {
  private stop?: () => void;
  private wanted = false;
  private read = () => 0;
  private word = 0;
  async start() {
    if (this.wanted) return;
    this.wanted = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio: true});
      if (!this.wanted) { stream.getTracks().forEach(t => t.stop()); return; }
      const sound = new AudioContext(), ear = sound.createAnalyser(), wave = new Float32Array(ear.fftSize = 512);
      sound.createMediaStreamSource(stream).connect(ear);
      this.read = () => { ear.getFloatTimeDomainData(wave); return Math.min(1, Math.sqrt(wave.reduce((a, v) => a + v * v, 0) / wave.length) * 9); };
      this.stop = () => { stream.getTracks().forEach(t => t.stop()); sound.close(); };
    } catch { /* the words alone move it then */ }
  }
  end() { this.wanted = false; this.stop?.(); this.stop = undefined; this.read = () => 0; }
  heard() { this.word = performance.now(); }
  level = () => Math.max(this.read(), .7 * Math.exp(-(performance.now() - this.word) / 300));
}

export type Voice = ReturnType<typeof useVoice>;
/** `heard` gets each finished sentence. It returns true to go on listening. */
export function useVoice(heard: (said: string) => boolean) {
  const [ready, setReady] = useState<Ready>();
  const [on, setOn] = useState(false);
  const [words, setWords] = useState('');
  const [note, setNote] = useState('');
  const now = useRef<Recogniser>(undefined);
  const [meter] = useState(() => new Meter());
  const hear = useRef(heard);
  hear.current = heard;

  useEffect(() => {
    const S = speech();
    if (!S?.available) { setReady('unavailable'); return; }
    S.available(WANT).then(setReady, () => setReady('unavailable'));
    return () => { now.current?.abort(); meter.end(); };
  }, []);

  function stop() { const r = now.current; now.current = undefined; r?.abort(); meter.end(); setOn(false); setWords(''); }

  function start() {
    setNote('');
    if (now.current) return;
    if (ready !== 'available') { setNote(ready === 'downloadable' ? 'get' : ready === 'downloading' ? 'The browser is still getting its speech pack. Try again in a minute.' : 'This browser can only listen by sending your voice to a company, so talking is off here. Chrome 139 or later can do it on this computer. You can type instead.'); return; }
    const r = new (speech()!)();
    Object.assign(r, {lang: LANG, continuous: true, interimResults: true, processLocally: true});
    r.onresult = e => {
      if (now.current !== r) return;
      meter.heard();
      let part = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const said = e.results[i][0].transcript.trim();
        if (!e.results[i].isFinal) { part += `${said} `; continue; }
        if (said && !hear.current(said)) { stop(); return; }
      }
      setWords(part.trim());
    };
    r.onaudiostart = () => { if (now.current === r) meter.start(); };
    r.onerror = e => { if (now.current === r && e.error !== 'no-speech' && e.error !== 'aborted') setNote(WHY[e.error] ?? 'Listening stopped. Try again.'); };
    r.onend = () => { if (now.current === r) stop(); };
    now.current = r;
    try { r.start(); setOn(true); } catch { stop(); setNote('Listening could not start. Try again.'); }
  }

  /** Only after a click: the browser downloads its own speech pack, once. */
  async function install() {
    setNote('Getting the speech pack. This can take a minute.');
    const done = await speech()?.install?.(WANT).catch(() => false);
    setReady(done ? 'available' : 'downloadable');
    setNote(done ? 'Ready. You can talk now.' : 'The speech pack could not be downloaded.');
  }
  return {level: meter.level, can: ready === 'available' || ready === 'downloadable', on, words, note, start, stop, install, toggle: () => (now.current ? stop() : start()), quiet: () => setNote('')};
}
