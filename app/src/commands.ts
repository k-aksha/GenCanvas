/** What can be opened, from the ring, with a key or by saying it. */
export type Place = 'new' | 'add' | 'documents' | 'history' | 'metrics' | 'docs' | 'settings' | 'start';
export type Command = Place | 'parsing' | 'ui' | 'menu' | 'close';

const NAMES: [Command, RegExp][] = [
  ['menu', /^(gen ?|jen ?)?(canvas|canva|menu|ring)$/],
  ['new', /^(a )?new (question|canvas)$/],
  ['add', /^add( (a|some|new|more|my|another))* (document|file)s?$|^upload( (a|some|new|more|my|another))*( (document|file)s?)?$/],
  ['documents', /^(my |all )*(documents|files|knowledge base)$/],
  ['history', /^(my )?(history|(past|earlier|saved|old) (answers|questions))$/],
  ['parsing', /^parsing( metrics)?$/],
  ['ui', /^generated ui( metrics)?$/],
  ['metrics', /^metrics$/],
  ['docs', /^(docs|guides|user guide)$/],
  ['settings', /^settings$/],
  ['start', /^(getting started|(the )?(tour|walkthrough))$/],
];
const ALONE: [Command, RegExp][] = [
  ['close', /^(close|close (it|this|that|menu|ring)|go back|back|never ?mind|cancel|stop( listening)?)$/],
  ['new', /^(start (over|again)|clear (the )?(canvas|screen))$/],
  ['history', /^(clear|delete|erase) (my |all )*history$/],  // opens it. Deleting still takes a click
];
const VERB = /^(open( up)?|show( me)?|go to|take me to|bring up|start) (the )?/;

/** Turns a spoken sentence into something to open, or nothing if it is a question.
 *  The whole sentence has to be the command: "what do the metrics in the report show" is a question. */
export function command(said: string): Command | undefined {
  let s = said.toLowerCase().replace(/[^\p{L}\p{N} ]/gu, ' ').replace(/\s+/g, ' ').trim();
  for (let was = ''; was !== s;) {
    was = s;
    s = s.replace(/^(hey|ok|okay|so|um|uh|now|please|and|just|can you|could you|i want to|i would like to|let s|let me) /, '').replace(/ (please|now|page|screen|for me)$/, '');
  }
  const find = (list: [Command, RegExp][], t: string) => list.find(([, is]) => is.test(t))?.[0];
  return find(ALONE, s) ?? find(NAMES, s.replace(VERB, '').replace(/^the /, '')) ?? undefined;
}
