export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, init).catch(() => { throw new Error('Cannot reach the server. Is it running?'); });
  if (!r.ok) {
    const detail = (await r.json().catch(() => null))?.detail;
    throw new Error(typeof detail === 'string' ? detail : `The server returned an error (${r.status}).`);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}
export const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
