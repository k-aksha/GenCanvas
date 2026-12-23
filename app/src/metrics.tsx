import {useEffect, useState, type ReactNode} from 'react';
import {api, message} from './api';
import {Chart} from './chart';

type ParseRow = {id: number; created: string; name: string | null; status: 'read' | 'failed' | 'refused'; reason: string | null; seconds: number | null; bytes: number | null; pages: number | null; pages_with_text: number | null; words: number | null; clean: number | null; tables: number | null};
type UiRow = {id: number; created: string; answer_id: number | null; question: string | null; status: 'checked' | 'drawn' | 'failed'; step: string | null; reason: string | null; view: string | null; components: string[]; notes: string[]; seconds: number | null};
type Report = {
  since: string;
  expected: {parse_failure_rate: number; clean_text: number; pages_with_text: number; ui_success: number; ui_seconds: number};
  parsing: {tried: number; failed: number; refused: number; failure_rate: number | null; bytes: number; pages: number; words: number; passages: number; clean: number | null; unreadable: number; pages_with_text: number | null; tables: number; rejected: number; log: ParseRow[]};
  ui: {tried: number; failed: number; success: number | null; drawn: number; seconds: number | null; held_back: number; changed: number; failed_at: [string, number][]; components: [string, number][]; log: UiRow[]};
};

const n = (v: number | null | undefined) => (v == null ? '–' : v.toLocaleString('en'));
const pct = (v: number | null) => (v == null ? '–' : `${v}%`);
const secs = (v: number | null) => (v == null ? '–' : `${v} s`);
const size = (b: number) => (b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(b ? 1 : 0, Math.round(b / 1e3))} KB`);
const plural = (v: number, one: string, many = `${one}s`) => `${n(v)} ${v === 1 ? one : many}`;
const when = (iso: string) => new Date(iso).toLocaleString('en', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false});

/** One figure. With an expected level it also says, in words, whether that level is met. */
function Kpi({label, value, note, expected, met}: {label: string; value: string; note: string; expected?: string; met?: boolean | null}) {
  return (
    <div className="kpi">
      <dt>{label}</dt>
      <dd>{value}</dd>
      <p>{note}</p>
      {expected && <p>Expected {expected}{met != null && <strong className={met ? 'good' : 'bad'}>{met ? ', met' : ', not met'}</strong>}</p>}
    </div>
  );
}

function Log<T extends {id: number}>({rows, problem, head, cells, empty}: {rows: T[]; problem: (r: T) => boolean; head: string[]; cells: (r: T) => ReactNode[]; empty: string}) {
  const [only, setOnly] = useState(false);
  const shown = only ? rows.filter(problem) : rows;
  return (
    <section className="log">
      <header><h2>Log</h2><label><input type="checkbox" checked={only} onChange={e => setOnly(e.target.checked)} />Only problems</label></header>
      {shown.length ? (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Log">
          <table>
            <thead><tr>{head.map(h => <th key={h} scope="col">{h}</th>)}</tr></thead>
            <tbody>{shown.map(r => <tr key={r.id}>{cells(r).map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : <p className="caption">{only && rows.length ? 'No problems recorded.' : empty}</p>}
    </section>
  );
}

const Result = ({bad, text, reason}: {bad: boolean; text: string; reason?: string | null}) => <><span className={bad ? 'bad' : ''}>{text}</span>{reason && <small>{reason}</small>}</>;

export function Metrics({kind, open}: {kind: 'parsing' | 'ui'; open: (answerId: number) => void}) {
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState('');
  useEffect(() => {
    const load = () => api<Report>('/metrics').then(r => { setReport(r); setError(''); }, e => setError(message(e)));
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, []);
  if (error) return <div className="stream"><p className="error" role="alert">{error}</p></div>;
  if (!report) return <div className="stream"><p className="caption" role="status">Loading the figures…</p></div>;
  const {expected: x, parsing: p, ui: u} = report;
  const since = new Date(report.since).toLocaleDateString('en', {day: 'numeric', month: 'long', year: 'numeric'});
  const read = p.log.filter(r => r.status === 'read' && r.words);

  if (kind === 'parsing') return (
    <div className="stream metrics">
      <p className="lead">How much came out of your documents, how clean it is, and what could not be read. Failures are recorded from {since}.</p>
      <dl className="kpis">
        <Kpi label="Data read" value={size(p.bytes)} note={`${plural(p.tried - p.failed, 'file')}, ${plural(p.pages, 'page')}, ${plural(p.words, 'word')}`} />
        <Kpi label="Clean text" value={pct(p.clean)} note={plural(p.unreadable, 'unreadable character')} expected={`${x.clean_text}% or more`} met={p.clean == null ? null : p.clean >= x.clean_text} />
        <Kpi label="Failure rate" value={pct(p.failure_rate)} note={`${n(p.failed)} of ${plural(p.tried, 'file')} failed${p.refused ? `, ${n(p.refused)} refused` : ''}`} expected={`${x.parse_failure_rate}% or less`} met={p.failure_rate == null ? null : p.failure_rate <= x.parse_failure_rate} />
        <Kpi label="Pages with text" value={pct(p.pages_with_text)} note="The rest are blank, or images" expected={`${x.pages_with_text}% or more`} met={p.pages_with_text == null ? null : p.pages_with_text >= x.pages_with_text} />
        <Kpi label="Tables found" value={n(p.tables)} note={`${plural(p.rejected, 'other shape')} looked like a table and ${p.rejected === 1 ? 'was' : 'were'} rejected`} />
        <Kpi label="Passages to search" value={n(p.passages)} note="Pieces the answers are drawn from" />
      </dl>
      {!!read.length && <div className="card"><Chart title="Words read from each document" data={{kind: 'bar', horizontal: true, labels: read.slice(0, 8).map(r => r.name ?? 'Removed document'), series: [{name: 'Words', values: read.slice(0, 8).map(r => r.words!)}]}} /></div>}
      <Log rows={p.log} problem={r => r.status !== 'read'} empty="No documents read yet." head={['When', 'Document', 'Result', 'Pages', 'Words', 'Clean', 'Tables', 'Time']}
        cells={r => [when(r.created), <span className="name">{r.name ?? 'Removed document'}</span>, <Result bad={r.status === 'failed'} text={{read: 'Read', failed: 'Failed', refused: 'Refused'}[r.status]} reason={r.reason} />, n(r.pages), n(r.words), pct(r.clean), n(r.tables), secs(r.seconds)]} />
    </div>
  );

  return (
    <div className="stream metrics">
      <p className="lead">Whether each answer became a working interface, and where it stopped if not. Failures are recorded from {since}.</p>
      <dl className="kpis">
        <Kpi label="Generated successfully" value={pct(u.success)} note={`${n(u.tried - u.failed)} of ${plural(u.tried, 'answer')} passed the A2UI check`} expected={`${x.ui_success}% or more`} met={u.success == null ? null : u.success >= x.ui_success} />
        <Kpi label="Failed" value={n(u.failed)} note={u.failed_at.length ? u.failed_at.map(([s, c]) => `${s}: ${c}`).join(', ') : 'None recorded'} />
        <Kpi label="Seen drawn on the page" value={n(u.drawn)} note={`of ${n(u.tried - u.failed)}; the rest have not been opened since logging began`} />
        <Kpi label="Typical time" value={secs(u.seconds)} note="Median, from question to interface" expected={`${x.ui_seconds} s or less`} met={u.seconds == null ? null : u.seconds <= x.ui_seconds} />
        <Kpi label="Text held back" value={n(u.held_back)} note="It gave figures that are not in the sources" />
        <Kpi label="View changed" value={n(u.changed)} note="The figures did not suit the model's choice" />
      </dl>
      {!!u.components.length && <div className="card"><Chart title="Components generated" data={{kind: 'bar', horizontal: true, labels: u.components.slice(0, 12).map(c => c[0]), series: [{name: 'Times used', values: u.components.slice(0, 12).map(c => c[1])}]}} /></div>}
      <Log rows={u.log} problem={r => r.status === 'failed' || r.notes.some(t => t !== 'counted by code')} empty="No answers generated yet." head={['When', 'Question', 'Result', 'View', 'Notes', 'Time']}
        cells={r => [when(r.created), r.answer_id && r.question ? <button className="name text" onClick={() => open(r.answer_id!)}>{r.question}</button> : <span className="name">{r.question ?? 'Removed answer'}</span>,
          <Result bad={r.status === 'failed'} text={{checked: 'Generated', drawn: 'Drawn', failed: 'Failed'}[r.status]} reason={r.status === 'failed' ? `${r.step}: ${r.reason}` : null} />, r.view ?? '–', <span className="name">{r.notes.join('; ') || '–'}</span>, secs(r.seconds)]} />
    </div>
  );
}
