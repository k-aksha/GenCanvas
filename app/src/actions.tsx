import {createContext, useContext} from 'react';

/** What the page around an interface can do for it. Leave one out and controls that need it are switched off. */
export type Actions = {ask?: (question: string) => void; open_documents?: () => void; busy?: boolean};
export const HostActions = createContext<Actions>({});
/** Set by a Modal: `open` around its trigger, `close` around its content. */
export const Dialog = createContext<{open?: () => void; close?: () => void}>({});

type Raw = {event?: {name?: string; context?: Record<string, unknown>}} | undefined;
type Use = {run?: () => void; why?: string};

/** Whether pressing something will do anything here, and what. An action nothing handles gets a reason instead of a function. */
export function useAction(send: unknown, raw: Raw): Use {
  const host = useContext(HostActions);
  const dialog = useContext(Dialog);
  const name = raw?.event?.name;
  const given = raw?.event?.context ?? {};
  if (dialog.open) return {run: dialog.open};
  if (name === 'close' && dialog.close) return {run: dialog.close};
  const works = name === 'set_data' ? typeof given.path === 'string' && given.path.startsWith('/') && 'value' in given
    : name === 'ask' ? !!host.ask && !!given.question
    : name === 'open_documents' && !!host.open_documents;
  if (!works || typeof send !== 'function') return {why: 'Not available in GenCanvas'};
  if (host.busy && name === 'ask') return {};  // switched off until the current answer is ready
  return {run: () => { send(); dialog.close?.(); }};
}
