import {Fragment, useEffect, useRef, useState, type ReactNode} from 'react';
import {Icon} from './icons';
import {APPLE, keysIn} from './keys';

// The guides are the Markdown files in /docs, so the app and the repository always say the same thing.
const FILES = import.meta.glob<string>('../../docs/*.md', {query: '?raw', import: 'default', eager: true});
const ORDER = ['start', 'documents', 'questions', 'models', 'agents', 'build', 'problems'];
const GUIDES = Object.entries(FILES)
  .map(([path, raw]) => [path, keysIn(raw, APPLE)])
  .map(([path, text]) => ({id: path.split('/').pop()!.replace('.md', ''), title: /^# (.+)/.exec(text)![1], text: text.replace(/^# .+\n+/, '')}))
  .sort((a, b) => (ORDER.indexOf(a.id) + 1 || 99) - (ORDER.indexOf(b.id) + 1 || 99));

export function Copy({text, what = 'Copy'}: {text: string; what?: string}) {
  const [said, setSaid] = useState('');
  const copy = () => navigator.clipboard.writeText(text).then(() => setSaid('Copied'), () => setSaid('Select it and copy'));
  useEffect(() => { if (said) { const t = setTimeout(() => setSaid(''), 2000); return () => clearTimeout(t); } }, [said]);
  return <button type="button" className="quiet" onClick={copy}><span role="status">{said || what}</span></button>;
}

export const Code = ({text}: {text: string}) => <div className="code"><pre tabIndex={0}>{text}</pre><Copy text={text} /></div>;

/** Bold, code and links inside a line. */
function inline(text: string, go: (id: string) => void): ReactNode[] {
  return text.split(/(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|https?:\/\/[^\s)]+[^\s).,])/).map((part, i) => {
    if (part.startsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith('`')) return <code key={i}>{part.slice(1, -1)}</code>;
    const link = /^\[(.+)\]\((.+)\)$/.exec(part);
    if (link?.[2].endsWith('.md')) return <button key={i} className="text" onClick={() => go(link[2].slice(0, -3))}>{link[1]}</button>;
    if (link || /^https?:/.test(part)) return <a key={i} href={link ? link[2] : part} target="_blank" rel="noreferrer">{link ? link[1] : part}</a>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** The small part of Markdown the guides use: headings, lists, tables, code and paragraphs. */
function blocks(text: string, go: (id: string) => void): ReactNode[] {
  return text.split(/(^```[\s\S]*?^```$)/m).flatMap((piece, i) => piece.startsWith('```')
    ? [<Code key={i} text={piece.split('\n').slice(1, -1).join('\n')} />]
    : piece.split(/\n{2,}/).map(b => b.trim()).filter(Boolean).map((b, j) => {
      const key = `${i}.${j}`, lines = b.split('\n');
      if (b.startsWith('## ')) return <h2 key={key}>{b.slice(3)}</h2>;
      if (b.startsWith('- ')) return <ul key={key}>{lines.map((l, n) => <li key={n}>{inline(l.slice(2), go)}</li>)}</ul>;
      if (/^\d+\. /.test(b)) return <ol key={key}>{lines.map((l, n) => <li key={n}>{inline(l.replace(/^\d+\. /, ''), go)}</li>)}</ol>;
      if (b.startsWith('|')) {
        const [head, , ...rows] = lines.map(l => l.split('|').slice(1, -1).map(c => c.trim()));
        return <div className="table-scroll" key={key} tabIndex={0} role="group" aria-label="Table"><table><thead><tr>{head.map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map((r, n) => <tr key={n}>{r.map((c, m) => <td key={m}>{inline(c, go)}</td>)}</tr>)}</tbody></table></div>;
      }
      return <p key={key}>{inline(b, go)}</p>;
    }));
}

export function Docs({page, go}: {page: string; go: (id: string) => void}) {
  const [find, setFind] = useState('');
  const top = useRef<HTMLDivElement>(null);
  const at = Math.max(0, GUIDES.findIndex(g => g.id === page));
  const guide = GUIDES[at], next = GUIDES[at + 1];
  const q = find.trim().toLowerCase();
  const shown = GUIDES.filter(g => !q || `${g.title} ${g.text}`.toLowerCase().includes(q));
  useEffect(() => { top.current?.scrollTo(0, 0); }, [page]);
  return (
    <div className="stream guides" ref={top}>
      <div className="guide-grid">
        <nav aria-label="Guides">
          <label className="find"><Icon name="search" /><input type="search" aria-label="Search the guides" placeholder="Search the guides" value={find} onChange={e => setFind(e.target.value)} /></label>
          <ul>{shown.map(g => <li key={g.id}><button className="row" aria-current={g === guide ? 'page' : undefined} onClick={() => go(g.id)}>{g.title}</button></li>)}</ul>
          {!shown.length && <p className="caption">No guide mentions that.</p>}
        </nav>
        <article className="card guide" key={guide.id}>
          <h1>{guide.title}</h1>
          {blocks(guide.text, go)}
          {next && <p className="onward">Next guide: <button className="text" onClick={() => go(next.id)}>{next.title}</button></p>}
        </article>
      </div>
    </div>
  );
}
