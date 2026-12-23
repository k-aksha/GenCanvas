import {A2uiSurface} from '@a2ui/react';
import {MessageProcessor} from '@a2ui/web_core';
import {useEffect, useMemo, useRef, useState} from 'react';
import {HostActions, type Actions} from './actions';
import {api} from './api';
import {catalog} from './catalog';

/** Tells the server whether the page could draw an answer, for the metrics. */
export const report = (log: number | undefined, ok: boolean, reason = '') => {
  if (log) api(`/metrics/ui/${log}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ok, reason})}).catch(() => {});
};

const NOTHING: Actions = {};

export function Surface({messages, log, actions = NOTHING}: {messages: any[]; log?: number; actions?: Actions}) {
  const [failed, setFailed] = useState(false);
  const surface = useMemo(() => {
    const p = new MessageProcessor([catalog]);
    p.processMessages(messages);
    return [...p.model.surfacesMap.values()][0];
  }, [messages]);
  // The renderer leaves out what it cannot draw and reports it only here.
  useEffect(() => {
    if (!surface) { report(log, false, 'No interface in the answer'); return; }
    const settled = setTimeout(() => report(log, true), 1000);
    const sub = surface.onError.subscribe(e => { console.error('A2UI', e); clearTimeout(settled); setFailed(true); report(log, false, String((e as {message?: string}).message ?? e)); });
    return () => { clearTimeout(settled); sub.unsubscribe(); };
  }, [surface, log]);
  const host = useRef(actions);
  host.current = actions;
  useEffect(() => {
    const sub = surface?.onAction.subscribe(({name, context}) => {
      if (name === 'ask') { const q = String(context.question ?? '').trim(); if (q) host.current.ask?.(q); }
      else if (name === 'open_documents') host.current.open_documents?.();
      else if (name === 'set_data') surface.dataModel.set(String(context.path), context.value, true);
    });
    return () => sub?.unsubscribe();
  }, [surface]);
  return (
    <>
      {surface && <HostActions.Provider value={actions}><A2uiSurface surface={surface} /></HostActions.Provider>}
      {(failed || !surface) && <p className="error" role="alert">Part of this answer could not be drawn.</p>}
    </>
  );
}
