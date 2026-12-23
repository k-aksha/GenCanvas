import {useMemo, useState} from 'react';
import catalogJson from '../../catalog/catalog.json';
import {WORKING} from './catalog';
import {Icon} from './icons';
import {Surface} from './surface';

type Prop = {description?: string; const?: string; enum?: string[]; default?: unknown};
type Shape = {description?: string; properties?: Record<string, Prop>; required?: string[]};
type Entry = {description?: string; properties: Record<string, Prop>; required: string[]};

// Components that accept checks keep their properties one level down, in allOf.
const ALL: [string, Entry][] = Object.entries((catalogJson as unknown as {components: Record<string, Shape & {allOf?: Shape[]}>}).components).map(([name, c]) => {
  const parts = [c, ...(c.allOf ?? [])];
  const checks: Record<string, Prop> = c.allOf ? {'@checks': {description: 'Rules the value must pass, each with a message.'}} : {};
  return [name, {description: c.description, properties: {...Object.assign({}, ...parts.map(p => p.properties)), ...checks}, required: parts.flatMap(p => p.required ?? [])}];
});

const GROUPS: [string, (name: string) => boolean][] = [
  ['Charts', n => n.endsWith('Chart') || n === 'Heatmap' || n === 'Gauge'],
  ['Figures and content', n => ['Metric', 'Table', 'Heading', 'Text', 'Alert', 'Badge', 'Image', 'ListItem', 'Progress', 'Steps'].includes(n)],
  ['Layout', n => ['Column', 'Row', 'Grid', 'Card', 'Tabs', 'Modal'].includes(n)],
  ['Buttons and forms', () => true],  // whatever is left, so a new component is never missing from the page
];

type Example = {id: string; kind: string; question: string; suits: string; avoid: string; messages: any[]};
/** The same files a model is trained on, so the page shows whether the app can draw them. */
const FILES = Object.values(import.meta.glob<{component: string; examples: Example[]}>('../../catalog/examples/*.json', {eager: true, import: 'default'}));
const EXAMPLES = new Map(FILES.map(f => [f.component, [...f.examples].sort((a, b) => Number(b.kind === 'typical') - Number(a.kind === 'typical'))]));
const KINDS: Record<string, string> = {minimal: 'Smallest', typical: 'Typical', nested: 'With others', bound: 'From data'};

function Item({name, entry}: {name: string; entry: Entry}) {
  const works = WORKING.has(name);
  const examples = works ? EXAMPLES.get(name) ?? [] : [];
  const [at, setAt] = useState(0);
  const [said, setSaid] = useState('');
  const shown = examples[at];
  // There is no conversation here, so say what a button would do instead of doing nothing.
  const actions = useMemo(() => ({ask: (q: string) => setSaid(`In an answer, this asks: “${q}”`), open_documents: () => setSaid('In an answer, this opens your documents.')}), []);
  const props = Object.entries(entry.properties).filter(([k]) => k !== 'component' && k !== 'id');
  return (
    <article className="card doc">
      <header><h3>{name}</h3><span className="state">{works ? 'Working' : 'Planned'}</span></header>
      <p className="caption">{entry.description}</p>
      {shown && <>
        <div className="pick">
          <label>Example<select aria-label={`Example of ${name}`} value={at} onChange={e => { setAt(Number(e.target.value)); setSaid(''); }}>{examples.map((e, i) => { const same = examples.slice(0, i).filter(x => x.kind === e.kind).length; return <option key={e.id} value={i}>{KINDS[e.kind] ?? e.kind}{same ? ` ${same + 1}` : ''}</option>; })}</select></label>
        </div>
        <div className="example" role="group" aria-label={`Example of ${name}`}><Surface key={shown.id} messages={shown.messages} actions={actions} /></div>
        <p className="caption" role="status">{said}</p>
        <p className="caption">For “{shown.question}” {shown.suits}</p>
      </>}
      <details><summary>Properties</summary>
        <dl className="props">{props.map(([k, p]) => (
          <div key={k}><dt>{k}{entry.required.includes(k) && <small>required</small>}</dt><dd>{p.description}{p.enum && <small>One of: {p.enum.join(', ')}</small>}</dd></div>
        ))}</dl>
      </details>
    </article>
  );
}

export function Components() {
  const [find, setFind] = useState('');
  const [show, setShow] = useState('all');
  const q = find.trim().toLowerCase();
  const shown = ALL.filter(([n, e]) => (!q || `${n} ${e.description}`.toLowerCase().includes(q)) && (show === 'all' || WORKING.has(n) === (show === 'working')));
  const groupOf = (n: string) => GROUPS.find(([, has]) => has(n))![0];
  const working = ALL.filter(([n]) => WORKING.has(n)).length;
  return (
    <div className="stream components">
      <p className="lead">The pieces an answer can be built from. {working === ALL.length ? `All ${ALL.length} work` : `${working} of ${ALL.length} work today; the rest are described in the catalog but cannot be drawn yet`}. Examples use invented content.</p>
      <div className="tools">
        <label className="find"><Icon name="search" /><input type="search" aria-label="Search components" placeholder="Search components" value={find} onChange={e => setFind(e.target.value)} /></label>
        <label>Show<select value={show} onChange={e => setShow(e.target.value)}><option value="all">Everything</option><option value="working">Working</option><option value="planned">Planned</option></select></label>
      </div>
      {GROUPS.map(([group]) => {
        const items = shown.filter(([n]) => groupOf(n) === group);
        return !!items.length && <section key={group}><h2>{group}</h2><div className="grid">{items.map(([n, e]) => <Item key={n} name={n} entry={e} />)}</div></section>;
      })}
      {!shown.length && <p className="nothing">No components match.</p>}
    </div>
  );
}
