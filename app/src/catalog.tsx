import {createComponentImplementation} from '@a2ui/react';
import {Catalog} from '@a2ui/web_core/catalog';
import {BASIC_FUNCTIONS, CommonSchemas} from '@a2ui/web_core/v1_0';
import {z} from 'zod';
import catalogJson from '../../catalog/catalog.json';
import {Chart, DataTable, notReady, type ChartData, type Series} from './chart';
import {controls} from './controls';
import {Children, S, V, number, part, text, word} from './helpers';

/** Plain (unbound) properties lose their type in the binder's inference, so read them as text. */
const plain = (props: object, key: string) => { const v = (props as Record<string, unknown>)[key]; return typeof v === 'string' ? v : undefined; };
const o = <T extends z.ZodRawShape>(shape: T) => z.object(shape);

const Column = part('Column', {children: CommonSchemas.ChildList, gap: word, align: word}, q => <div className={`column gap-${q.p.gap ?? 'md'} align-${q.p.align ?? 'stretch'}`}><Children {...q} /></div>);
const Heading = createComponentImplementation({name: 'Heading', schema: o({text: S, level: z.string().optional()})}, ({props}) => (plain(props, 'level') === 'h3' ? <h3>{text(props.text)}</h3> : <h2>{text(props.text)}</h2>));
const Text = part('Text', {text: S, variant: word}, ({p}) => <p className={p.variant === 'caption' || p.variant === 'muted' ? p.variant : ''}>{text(p.text)}</p>);
const Alert = part('Alert', {title: S, message: S.optional(), tone: word}, ({p}) => (
  <div className="alert" role="note"><strong className={p.tone && p.tone !== 'info' ? `tone-${p.tone}` : ''}>{text(p.title)}</strong><p>{text(p.message)}</p></div>
));

/** A small line of recent values, with no scale: it shows the direction only. */
function Trend({values}: {values: number[]}) {
  const low = Math.min(...values), span = Math.max(...values) - low || 1;
  const points = values.map((v, i) => `${(i / (values.length - 1)) * 116 + 2},${26 - ((v - low) / span) * 24}`).join(' ');
  return <svg className="trend" viewBox="0 0 120 28" role="img" aria-label={`Recent values: ${values.join(', ')}`}><polyline points={points} /></svg>;
}
const Metric = part('Metric', {label: S, value: V, change: S.optional(), tone: word, trend: V.optional(), status: S.optional()}, ({p}) => {
  const trend = Array.isArray(p.trend) ? p.trend.filter(v => typeof v === 'number') : [];
  const waiting = notReady(p.status);
  return (
    <div className="metric"><span>{text(p.label)}</span>{waiting ?? <>
      <strong>{text(p.value)}</strong>
      {p.change && <small className={p.tone ? `tone-${p.tone}` : ''}>{text(p.change)}</small>}
      {trend.length > 1 && <Trend values={trend} />}
    </>}</div>
  );
});
const Table = createComponentImplementation({name: 'Table', schema: o({columns: V, rows: V, status: S.optional()})}, ({props}) => {
  const body = ((props.rows as unknown as unknown[][]) ?? []).map(r => r.map(text));
  return notReady(props.status, 'No records to show.') ?? (body.length ? <DataTable head={(props.columns as unknown as string[]) ?? []} body={body} /> : <p className="chart-state">No records to show.</p>);
});

const chart = (name: string, kind: ChartData['kind']) => createComponentImplementation(
  {name, schema: o({
    title: S.optional(), status: S.optional(), labels: V.optional(), series: V.optional(), values: V.optional(), bars: V.optional(), lines: V.optional(),
    unit: z.string().optional(), barUnit: z.string().optional(), lineUnit: z.string().optional(), xLabel: S.optional(), yLabel: S.optional(),
    xLabels: V.optional(), yLabels: V.optional(), value: V.optional(), min: z.number().optional(), max: z.number().optional(), target: z.number().optional(),
    variant: z.string().optional(), orientation: z.string().optional(),
  })},
  ({props}) => (
    <Chart title={text(props.title)} status={props.status as string | undefined} data={{
      kind, labels: (kind === 'heatmap' ? props.xLabels : props.labels) as unknown as string[], rowLabels: props.yLabels as unknown as string[], cells: kind === 'heatmap' ? (props.values as unknown as number[][]) : undefined,
      value: number(props.value), min: number(props.min), max: number(props.max), target: number(props.target), values: props.values as unknown as number[], bars: props.bars as unknown as Series[], lines: props.lines as unknown as Series[],
      ...(kind === 'scatter' ? {points: props.series as unknown as ChartData['points']} : {series: props.series as unknown as Series[]}),
      unit: plain(props, 'unit') ?? plain(props, 'barUnit'), lineUnit: plain(props, 'lineUnit'), xLabel: text(props.xLabel), yLabel: text(props.yLabel),
      horizontal: plain(props, 'orientation') === 'horizontal', variant: plain(props, 'variant') as ChartData['variant'],
    }} />
  ),
);

const built = [
  Column, Heading, Text, Alert, Metric, Table,
  chart('LineChart', 'line'), chart('BarChart', 'bar'), chart('PieChart', 'pie'), chart('FunnelChart', 'funnel'), chart('ComboChart', 'combo'), chart('ScatterChart', 'scatter'),
  chart('Heatmap', 'heatmap'), chart('RadarChart', 'radar'), chart('Gauge', 'gauge'),
  ...controls,
];
// Checks and text formatting. openUrl is left out: an answer must not open internet addresses.
const functions = BASIC_FUNCTIONS.filter(f => f.name !== 'openUrl');
export const catalog = new Catalog(catalogJson.catalogId, '1.0', built, functions);
/** Names of the components this app can draw. */
export const WORKING = new Set(built.map(c => c.name));
