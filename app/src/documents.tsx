import {useEffect, useState, type DragEvent, type ReactNode} from 'react';
import {api, message} from './api';
import {Icon} from './icons';
import {ENTER, TOUCH} from './keys';

export type Doc = {id: number; name: string; chunks: number; tables: {title: string; page: number; rows: number}[]; added?: string; bytes?: number; pages?: number | null; pages_with_text?: number; words?: number; clean?: number | null};
export type Job = {id: number; name: string; state: 'waiting' | 'reading' | 'failed'; percent: number; stage: string; error: string | null};
type Found = {count: number; page?: number | null; before?: string; match?: string; after?: string};

const ACCEPT = '.pdf,.md,.txt,.jpg,.jpeg,.png';
const kindOf = (name: string) => name.split('.').pop()!.toLowerCase();
const n = (v: number) => v.toLocaleString('en');
const plural = (v: number, one: string) => `${n(v)} ${one}${v === 1 ? '' : 's'}`;
/** Text that came out damaged, or many pages with no text at all. */
const needsLook = (d: Doc) => (d.clean != null && d.clean < 98) || (!!d.pages && (d.pages_with_text ?? 0) / d.pages < 0.95);

/** Files on their way in. Asks the server how far they are only while there are any. */
export function useUploads(reload: () => Promise<void>) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const active = jobs.filter(j => j.state !== 'failed').length;
  const refresh = () => api<Job[]>('/uploads').then(j => { setJobs(j); setError(''); }, e => setError(message(e)));
  useEffect(() => { refresh(); }, []);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(refresh, 400);
    return () => clearInterval(t);
  }, [active > 0]);
  useEffect(() => { reload(); }, [jobs.length]);  // a finished file leaves this list and joins the documents
  async function add(files: File[]) {
    if (!files.length) return;
    const body = new FormData();
    files.forEach(f => body.append('files', f));
    setSending(true); setError('');
    try { await api('/uploads', {method: 'POST', body}); await refresh(); } catch (e) { setError(message(e)); }
    setSending(false);
  }
  async function dismiss(id: number) {
    try { await api(`/uploads/${id}`, {method: 'DELETE'}); } catch { /* it has just started or finished */ }
    await refresh();
  }
  return {jobs, active, sending, error, add, dismiss, refresh};
}
export type Uploads = ReturnType<typeof useUploads>;

export function FilePicker({uploads, className, label, children, focus}: {uploads: Uploads; className: string; label: string; children: ReactNode; focus?: boolean}) {
  return (
    <label className={`picker ${className}`} title={label}>
      <input type="file" multiple autoFocus={focus} onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.click(); }} aria-label={label} accept={ACCEPT} onChange={e => { uploads.add([...(e.target.files ?? [])]); e.target.value = ''; }} />
      {children}
    </label>
  );
}

export const FileTile = ({name}: {name: string}) => <span className="tile" aria-hidden="true">{kindOf(name).slice(0, 4)}</span>;

export function Progress({job}: {job: Job}) {
  return (
    <div className="progress">
      <div role="progressbar" aria-label={`Reading ${job.name}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.percent}><i style={{transform: `scaleX(${job.percent / 100})`}} /></div>
      <p><span>{job.stage}</span><strong>{job.percent}%</strong></p>
    </div>
  );
}

function JobCard({job, dismiss}: {job: Job; dismiss: (id: number) => void}) {
  return (
    <article className="card doc" aria-busy={job.state === 'reading'}>
      <header><FileTile name={job.name} /><h2>{job.name}</h2></header>
      {job.state === 'failed'
        ? <p className="error" role="alert">{job.error}</p>
        : <Progress job={job} />}
      {job.state !== 'reading' && <footer><button className="quiet" onClick={() => dismiss(job.id)}>{job.state === 'failed' ? 'Dismiss' : 'Cancel'}</button></footer>}
    </article>
  );
}

type Gone = {id: string; name: string; days_left: number};

/** Documents taken out in the last 30 days. Putting one back reads it again, so it shows up as a file on its way in. */
function RecentlyRemoved({docs, uploads}: {docs: Doc[]; uploads: Uploads}) {
  const [gone, setGone] = useState<Gone[]>([]);
  const [asking, setAsking] = useState('');
  const [error, setError] = useState('');
  const load = () => api<Gone[]>('/removed').then(setGone, e => setError(message(e)));
  useEffect(() => { load(); }, [docs.length, uploads.jobs.length]);
  async function act(work: () => Promise<unknown>) {
    setError('');
    try { await work(); } catch (e) { setError(message(e)); }
    setAsking('');
    await Promise.all([load(), uploads.refresh()]);
  }
  if (!gone.length && !error) return null;
  return (
    <section className="gone" aria-labelledby="gone">
      <h2 id="gone">Recently removed</h2>
      <p className="caption">Kept for 30 days after you remove them, then deleted.</p>
      {error && <p className="error" role="alert">{error}</p>}
      <ul>{gone.map(d => (
        <li key={d.id}>
          <FileTile name={d.name} />
          <span className="two"><span className="clip" title={d.name}>{d.name}</span><small>{plural(d.days_left, 'day')} left</small></span>
          {asking === d.id ? <>
            <button className="danger" autoFocus onClick={() => act(() => api(`/removed/${d.id}`, {method: 'DELETE'}))}>Delete now</button>
            <button onClick={() => setAsking('')}>Keep it</button>
          </> : <>
            <button className="quiet" onClick={() => act(() => api(`/removed/${d.id}/restore`, {method: 'POST'}))} aria-label={`Put back ${d.name}`}>Put back</button>
            <button className="quiet" onClick={() => setAsking(d.id)} aria-label={`Delete ${d.name} now`}>Delete now</button>
          </>}
          {asking === d.id && <p className="caption">This cannot be undone. The daily backups are deleted too, so no copy of it stays in them.</p>}
        </li>
      ))}</ul>
    </section>
  );
}

/** One large target for the mouse, a drop or the Enter key. */
export function AddDocuments({docs, uploads, done}: {docs: Doc[]; uploads: Uploads; done: () => void}) {
  const [over, setOver] = useState(false);
  return (
    <div className="stream adding" onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }} onDrop={e => { e.preventDefault(); setOver(false); uploads.add([...e.dataTransfer.files]); }}>
      <FilePicker uploads={uploads} className={`target ${over ? 'over' : ''}`} label="Choose documents" focus><Icon name="plus" /><strong>Choose documents</strong><span className="caption">{TOUCH ? '' : `Press ${ENTER}, or drop them anywhere here. `}PDF, Markdown, text or photos, up to 50 MB each.</span></FilePicker>
      {uploads.error && <p className="error" role="alert">{uploads.error}</p>}
      <div className="grid">{uploads.jobs.map(j => <JobCard key={j.id} job={j} dismiss={uploads.dismiss} />)}</div>
      <p className="caption" role="status">{uploads.sending ? 'Adding your files…' : docs.length ? `${plural(docs.length, 'document')} ready to ask about.` : 'They stay on this computer.'}</p>
      {!!docs.length && <button className="primary" onClick={done}>Ask a question</button>}
    </div>
  );
}

export function Documents({docs, reload, uploads}: {docs: Doc[]; reload: () => Promise<void>; uploads: Uploads}) {
  const [find, setFind] = useState('');
  const [found, setFound] = useState<{q: string; hits: Record<number, Found>}>();
  const [kind, setKind] = useState('all');
  const [show, setShow] = useState('all');
  const [sort, setSort] = useState('newest');
  const [confirming, setConfirming] = useState<number>();
  const [removing, setRemoving] = useState(false);
  const [over, setOver] = useState(false);
  const [error, setError] = useState('');
  const q = find.trim();

  useEffect(() => {
    if (q.length < 2) { setFound(undefined); return; }
    let current = true;
    const t = setTimeout(() => api<Record<number, Found>>(`/documents/search?q=${encodeURIComponent(q)}`)
      .then(hits => { if (current) { setFound({q, hits}); setError(''); } }, e => { if (current) setError(message(e)); }), 250);
    return () => { current = false; clearTimeout(t); };
  }, [q, docs.length]);

  async function remove(id: number) {
    setRemoving(true); setError('');
    try { await api(`/documents/${id}`, {method: 'DELETE'}); } catch (e) { setError(message(e)); }
    await reload();
    setRemoving(false); setConfirming(undefined);
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); uploads.add([...e.dataTransfer.files]); };

  const hits = found && found.q === q ? found.hits : {};
  const named = (d: Doc) => d.name.toLowerCase().includes(q.toLowerCase());
  const searching = q.length >= 2 && found?.q !== q;
  const shown = docs
    .filter(d => (!q || named(d) || hits[d.id]) && (kind === 'all' || kindOf(d.name) === kind)
      && (show === 'all' || (show === 'tables' ? d.tables.length > 0 : needsLook(d))))
    .sort((a, b) => (sort === 'name' ? a.name.localeCompare(b.name) : sort === 'longest' ? (b.words ?? 0) - (a.words ?? 0) : (b.added ?? '').localeCompare(a.added ?? '')));
  const filtered = !!q || kind !== 'all' || show !== 'all';

  return (
    <div className={`library ${over ? 'dropping' : ''}`} onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }} onDrop={drop}>
      <div className="stream">
        <div className="tools">
          <label className="find"><Icon name="search" /><input type="search" aria-label="Search names and text" placeholder="Search names and text" value={find} onChange={e => setFind(e.target.value)} /></label>
          <label>Type<select value={kind} onChange={e => setKind(e.target.value)}><option value="all">All types</option><option value="pdf">PDF</option><option value="md">Markdown</option><option value="txt">Text</option></select></label>
          <label>Show<select value={show} onChange={e => setShow(e.target.value)}><option value="all">All</option><option value="tables">With tables</option><option value="look">Needs a look</option></select></label>
          <label>Sort<select value={sort} onChange={e => setSort(e.target.value)}><option value="newest">Newest</option><option value="name">Name</option><option value="longest">Longest</option></select></label>
          <FilePicker uploads={uploads} className="primary" label="Add documents"><Icon name="plus" />Add documents</FilePicker>
        </div>
        {(error || uploads.error) && <p className="error" role="alert">{error || uploads.error}</p>}
        <p className="caption" role="status">
          {uploads.sending ? 'Adding your files…' : searching ? 'Searching…' : `${filtered ? `${shown.length} of ${plural(docs.length, 'document')}` : plural(docs.length, 'document')}${uploads.active ? `, ${plural(uploads.active, 'file')} being read` : ''}. Drop files anywhere here to add them.`}
        </p>
        <div className="grid">
          {uploads.jobs.map(j => <JobCard key={`job${j.id}`} job={j} dismiss={uploads.dismiss} />)}
          {shown.map(d => {
            const hit = hits[d.id];
            return (
              <article className="card doc" key={d.id}>
                <header><FileTile name={d.name} /><h2>{d.name}</h2></header>
                <p className="caption">{[d.pages ? plural(d.pages, 'page') : '', d.words ? plural(d.words, 'word') : plural(d.chunks, 'passage'), d.tables.length ? plural(d.tables.length, 'table') : ''].filter(Boolean).join(', ')}{d.added && `. Added ${new Date(d.added).toLocaleDateString('en', {day: 'numeric', month: 'short', year: 'numeric'})}`}</p>
                {needsLook(d) && <p className="caption">{[d.pages && d.pages_with_text! < d.pages ? `${plural(d.pages - d.pages_with_text!, 'page')} had no text (blank, or an image).` : '', d.clean != null && d.clean < 98 ? `Only ${d.clean}% of the text is clean.` : ''].join(' ')}</p>}
                {hit?.match && <blockquote><span className="caption">{hit.count === 1 ? '1 match' : `${n(hit.count)} matches`}{hit.page ? `, first on page ${hit.page}` : ''}</span>{hit.before}<mark>{hit.match}</mark>{hit.after}</blockquote>}
                {!!d.tables.length && !hit && <details><summary>Show tables</summary><ul>{d.tables.map((t, i) => <li key={i}>{t.title} <span>page {t.page}, {plural(t.rows, 'row')}</span></li>)}</ul></details>}
                {confirming === d.id ? (
                  <div className="confirm">
                    <p>Remove this document? You can put it back for 30 days. Your saved answers stay.</p>
                    <button className="danger" autoFocus disabled={removing} onClick={() => remove(d.id)}>{removing ? 'Removing…' : 'Remove document'}</button>
                    <button disabled={removing} onClick={() => setConfirming(undefined)}>Keep it</button>
                  </div>
                ) : <footer><button className="quiet" onClick={() => setConfirming(d.id)} aria-label={`Remove ${d.name}`}>Remove</button></footer>}
              </article>
            );
          })}
        </div>
        {!shown.length && !searching && !uploads.jobs.length && <p className="nothing">{docs.length ? 'No documents match.' : 'No documents yet. Add PDF, Markdown, text or photo files, as many as you like.'}</p>}
        <RecentlyRemoved docs={docs} uploads={uploads} />
      </div>
    </div>
  );
}
