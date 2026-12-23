import {createComponentImplementation} from '@a2ui/react';
import {CommonSchemas} from '@a2ui/web_core/v1_0';
import type {ReactNode} from 'react';
import {z} from 'zod';

export const S = CommonSchemas.DynamicString;
export const V = CommonSchemas.DynamicValue;
export const word = z.string().optional();
export const text = (v: unknown) => (v == null ? '' : String(v));
export const number = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined);

type Child = string | {id: string; basePath?: string};
export type Part = {
  /** Resolved values, with a `setX` for each one that can be bound. */
  p: Record<string, any>;
  /** The properties as written in the message, before paths are followed. */
  raw: Record<string, any>;
  child: (c: Child | undefined) => ReactNode;
};

/** A component whose properties are read loosely: the server has already checked them against the catalog. */
export const part = (name: string, shape: z.ZodRawShape, Draw: (part: Part) => ReactNode) =>
  createComponentImplementation({name, schema: z.object(shape)}, ({props, buildChild, context}) => (
    <Draw p={props as Record<string, any>} raw={context.componentModel.properties} child={c => (c == null ? null : typeof c === 'string' ? buildChild(c) : buildChild(c.id, c.basePath))} />
  ));

/** The children of a layout, each in its own box. A list bound to an empty array says so instead of leaving a gap. */
export function Children({p, raw, child}: Part) {
  const list = p.children as Child[] | undefined;
  if (!list?.length) return raw.children && !Array.isArray(raw.children) ? <p className="caption">Nothing to show.</p> : null;
  return <>{list.map((c, i) => <div key={typeof c === 'string' ? c : i}>{child(c)}</div>)}</>;
}
