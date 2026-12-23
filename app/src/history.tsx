import {useState} from 'react';
import {api, message} from './api';
import {Icon} from './icons';

type Saved = {id: number; question: string};

/** Every saved answer. Type to narrow the list, press Enter to open the first. */
export function History<A extends Saved>({answers, isChart, open, cleared}: {answers: A[]; isChart: (a: A) => boolean; open: (a: A) => void; cleared: () => Promise<void>}) {
  const [find, setFind] = useState('');
  const [clearing, setClearing] = useState<'ask' | 'busy'>();  // clearing the history asks first
  const [error, setError] = useState('');
  const q = find.trim().toLowerCase();
  const shown = answers.filter(a => a.question.toLowerCase().includes(q));
  async function clear() {
    setClearing('busy'); setError('');
    try { await api('/board', {method: 'DELETE'}); await cleared(); } catch (e) { setError(message(e)); }
    setClearing(undefined);
  }
  return (
    <div className="stream history">
      <form className="tools" onSubmit={e => { e.preventDefault(); if (shown[0]) open(shown[0]); }}>
        <label className="find"><Icon name="search" /><input autoFocus type="search" aria-label="Find an answer" placeholder="Find an answer" value={find} onChange={e => setFind(e.target.value)} /></label>
        {!!answers.length && !clearing && <button type="button" className="secondary" onClick={() => setClearing('ask')}>Clear history</button>}
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {clearing && (
        <div className="card confirm" role="group" aria-label="Clear history" onKeyDown={e => { if (e.key === 'Escape' && clearing === 'ask') { e.stopPropagation(); setClearing(undefined); } }}>
          <p>Delete {answers.length === 1 ? 'your saved question and its answer' : `all ${answers.length} saved questions and their answers`}? This cannot be undone, and the daily backups are deleted too. Your documents stay.</p>
          <button className="danger" disabled={clearing === 'busy'} onClick={clear}>{clearing === 'busy' ? 'Clearing…' : 'Clear history'}</button>
          <button autoFocus disabled={clearing === 'busy'} onClick={() => setClearing(undefined)}>Keep it</button>
        </div>
      )}
      {shown.length ? <ul>{shown.map(a => <li key={a.id}><button className="row" onClick={() => open(a)} title={a.question}><Icon name={isChart(a) ? 'chart' : 'text'} /><span className="clip">{a.question}</span></button></li>)}</ul>
        : <p className="nothing">{q ? 'No matching questions.' : 'Your questions and their answers are kept here.'}</p>}
    </div>
  );
}
