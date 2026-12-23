import {BarChart, FunnelChart, HeatmapChart, LineChart, PieChart, RadarChart, ScatterChart} from 'echarts/charts';
import {AriaComponent, GridComponent, LegendComponent, RadarComponent, TooltipComponent, VisualMapComponent} from 'echarts/components';
import * as echarts from 'echarts/core';
import {SVGRenderer} from 'echarts/renderers';
import {useEffect, useRef, useState} from 'react';
import {useDark} from './theme';

echarts.use([BarChart, LineChart, PieChart, ScatterChart, FunnelChart, HeatmapChart, RadarChart, RadarComponent, VisualMapComponent, GridComponent, LegendComponent, TooltipComponent, AriaComponent, SVGRenderer]);

/** null is a figure the document leaves out. It is drawn as a gap, never as zero. */
export type Series = {name: string; values: (number | null)[]};
export type ChartData = {
  kind: 'line' | 'bar' | 'pie' | 'funnel' | 'combo' | 'scatter' | 'heatmap' | 'radar' | 'gauge';
  labels?: string[];
  series?: Series[];
  values?: number[];
  bars?: Series[];
  lines?: Series[];
  points?: {name: string; points: number[][]}[];
  unit?: string;
  lineUnit?: string;
  xLabel?: string;
  yLabel?: string;
  horizontal?: boolean;
  variant?: 'line' | 'area' | 'stackedArea' | 'grouped' | 'stacked' | 'percent' | 'donut' | 'pie';
  rowLabels?: string[];
  cells?: number[][];
  value?: number;
  min?: number;
  max?: number;
  target?: number;
};

// Cool hues only, in an order checked for colour-blind separation on each surface.
const LIGHT = {
  colors: ['#008a75', '#6a3fb5', '#0a93b8', '#8250d8', '#c93d92', '#2468cf'],
  surface: '#ffffff', ink: '#14202b', muted: '#526070', grid: '#dde4eb', axis: '#aab6c2', low: '#d3ebe6', high: '#0b5f57', below: '#a02c72', middle: '#eceff2',
};
const DARK = {
  colors: ['#00a58c', '#9b78ee', '#55a83e', '#8460d8', '#d65aa6', '#4a8df0'],
  surface: '#1a1b1c', ink: '#eeeeef', muted: '#a5a7aa', grid: '#303234', axis: '#55585c', low: '#18332f', high: '#6fdccb', below: '#f08fc6', middle: '#2e3033',
};
// ECharts measures text itself, so it needs a real font name, not 'inherit'.
const FONT = 'Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", sans-serif';
const MONEY = /^[$€£₹¥]$/;
export function format(n: number | null | undefined, unit = '', compact = false): string {
  if (n == null) return 'No figure';
  const s = new Intl.NumberFormat('en', compact && Math.abs(n) >= 10000 ? {notation: 'compact'} : {maximumFractionDigits: 2}).format(Math.abs(n));
  return (n < 0 ? '−' : '') + (MONEY.test(unit) ? unit + s : unit === '%' ? s + '%' : unit ? `${s} ${unit}` : s);
}

const rgb = (hex: string) => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const mix = (a: string, b: string, t: number) => rgb(a).map((v, i) => v + (rgb(b)[i] - v) * t);
/** Black or white, whichever reads better on the colour. One of them always passes 4.5 to 1. */
const inkOn = (c: number[]) => {
  const [r, g, b] = c.map(v => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.179 ? '#000000' : '#ffffff';
};

function options(d: ChartData, t: typeof LIGHT, width: number, height: number): echarts.EChartsCoreOption {
  const text = {color: t.muted, fontFamily: FONT, fontSize: 12};
  const labels = d.labels ?? [];
  const stacked = d.variant === 'stacked' || d.variant === 'percent' || d.variant === 'stackedArea';
  const base = {
    color: t.colors, textStyle: {fontFamily: FONT}, animationDuration: 300, aria: {enabled: true},
    tooltip: {backgroundColor: t.surface, borderColor: t.grid, textStyle: {color: t.ink, fontSize: 13}, confine: true},
  };
  const legend = (names: string[]) => (names.length > 1 ? {legend: {top: 0, left: 0, icon: 'roundRect', itemWidth: 10, itemHeight: 10, itemGap: 16, textStyle: text, data: names}} : {});
  const category = (extra = {}) => ({type: 'category', data: labels, axisTick: {show: false}, axisLine: {lineStyle: {color: t.axis}}, axisLabel: text, ...extra});
  const value = (unit = '', extra = {}) => ({type: 'value', axisLabel: {...text, hideOverlap: true, formatter: (v: number) => format(v, unit, true)}, splitLine: {lineStyle: {color: t.grid}}, splitNumber: 4, ...extra});
  const bar = (s: Series, unit = '', extra = {}) => ({
    type: 'bar', name: s.name, data: s.values, barMaxWidth: 24, barGap: '10%',
    itemStyle: {borderRadius: stacked ? 0 : d.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0], borderColor: t.surface, borderWidth: stacked ? 1 : 0},
    stack: stacked ? 'all' : undefined, tooltip: {valueFormatter: (v: number) => format(v, unit)}, ...extra,
  });
  const line = (s: Series, unit = '', extra = {}) => ({
    type: 'line', name: s.name, data: s.values, symbol: 'circle', symbolSize: 8, showSymbol: s.values.length <= 12,
    lineStyle: {width: 2, cap: 'round', join: 'round'}, itemStyle: {borderColor: t.surface, borderWidth: 2},
    endLabel: {show: true, color: t.ink, formatter: (p: {value: number}) => format(p.value, unit, true)},
    tooltip: {valueFormatter: (v: number) => format(v, unit)}, ...(d.variant === 'area' || stacked ? {areaStyle: {opacity: stacked ? 0.35 : 0.16}, stack: stacked ? 'all' : undefined} : {}), ...extra,
  });

  switch (d.kind) {
    case 'pie': {
      const share = (p: number) => format(Math.round(p * 10) / 10, '%');
      const total = (d.values ?? []).reduce((a, b) => a + b, 0) || 1;
      const narrow = width < 420;  // no room beside the ring, so the names and shares go in a list above it
      return {...base, ...(narrow ? {legend: {top: 0, left: 0, icon: 'roundRect', itemWidth: 10, itemHeight: 10, itemGap: 12, textStyle: {...text, color: t.ink}, formatter: (name: string) => `${name} ${share(((d.values?.[labels.indexOf(name)] ?? 0) / total) * 100)}`}} : {}), tooltip: {...base.tooltip, trigger: 'item', formatter: (p: {name: string; value: number; percent: number}) => `${echarts.format.encodeHTML(p.name)}<br/><b>${format(p.value, d.unit)}</b> (${format(Math.round(p.percent * 10) / 10, '%')})`},
        series: [{type: 'pie', radius: [d.variant === 'pie' ? 0 : narrow ? '40%' : '48%', narrow ? '64%' : '74%'], center: ['50%', narrow ? '62%' : '50%'], data: labels.map((name, i) => ({name, value: d.values?.[i]})), itemStyle: {borderColor: t.surface, borderWidth: 2},
          label: {show: !narrow, color: t.ink, formatter: (p: {name: string; percent: number}) => `${p.name}\n${format(Math.round(p.percent * 10) / 10, '%')}`, lineHeight: 17}, labelLine: {show: !narrow, lineStyle: {color: t.axis}}}]};
    }
    case 'funnel':
      return {...base, tooltip: {...base.tooltip, trigger: 'item', valueFormatter: (v: number) => format(v, d.unit)},
        series: [{type: 'funnel', sort: 'none', gap: 2, left: width < 300 ? 0 : '5%', width: width < 300 ? '38%' : '60%', top: 8, bottom: 8, itemStyle: {color: t.colors[0], borderWidth: 0},
          label: {position: 'right', color: t.ink, formatter: (p: {name: string; value: number}) => `${p.name}  ${format(p.value, d.unit)}`}, data: labels.map((name, i) => ({name, value: d.values?.[i]}))}]};
    case 'scatter':
      return {...base, ...legend((d.points ?? []).map(p => p.name)), grid: {left: 8, right: 24, top: 32, bottom: 32, containLabel: true}, tooltip: {...base.tooltip, trigger: 'item'},
        xAxis: value('', {name: d.xLabel, nameLocation: 'middle', nameGap: 30, nameTextStyle: text, scale: true}), yAxis: value('', {name: d.yLabel, nameTextStyle: {...text, align: 'left'}, scale: true}),
        series: (d.points ?? []).map(p => ({type: 'scatter', name: p.name, data: p.points, symbolSize: 10, itemStyle: {borderColor: t.surface, borderWidth: 2}}))};
    // Two panels sharing the labels: two scales on one plot would suggest a link that is not in the data.
    case 'combo': {
      const room = height - 40 - 28 - 26;  // legend, labels, and a gap so the two scales never touch
      const upper = Math.round(room * 0.64);
      return {...base, ...legend([...(d.bars ?? []), ...(d.lines ?? [])].map(s => s.name)), tooltip: {...base.tooltip, trigger: 'axis'}, axisPointer: {link: [{xAxisIndex: 'all'}]},
        grid: [{left: 60, right: 56, top: 40, height: upper}, {left: 60, right: 56, bottom: 28, height: room - upper}],
        xAxis: [category({gridIndex: 0, axisLabel: {show: false}}), category({gridIndex: 1})],
        yAxis: [value(d.unit, {gridIndex: 0}), value(d.lineUnit, {gridIndex: 1, splitNumber: 2})],
        series: [...(d.bars ?? []).map(s => bar(s, d.unit)), ...(d.lines ?? []).map(s => line(s, d.lineUnit, {xAxisIndex: 1, yAxisIndex: 1}))]};
    }
    case 'heatmap': {
      const all = (d.cells ?? []).flat();
      const least = Math.min(...all), most = Math.max(...all);
      const crosses = least < 0 && most > 0;  // figures on both sides of zero get two hues around a neutral middle
      const edge = Math.max(-least, most);
      const [from, to] = crosses ? [-edge, edge] : [least, most === least ? least + 1 : most];
      const paint = (v: number) => { const at = (v - from) / (to - from); return !crosses ? mix(t.low, t.high, at) : at < 0.5 ? mix(t.below, t.middle, at * 2) : mix(t.middle, t.high, at * 2 - 1); };
      const side = Math.min(width * 0.36, 150, 24 + 8 * Math.max(0, ...(d.rowLabels ?? []).map(l => l.length)));
      const longest = Math.max(0, ...all.map(v => format(v, d.unit, true).length));
      const roomy = (width - side - 8) / (labels.length || 1) > longest * 7 + 6;  // otherwise the figures are in the tooltip and the table
      return {...base, tooltip: {...base.tooltip, trigger: 'item', formatter: (p: {value: number[]}) => `${echarts.format.encodeHTML(`${d.rowLabels?.[p.value[1]]}, ${labels[p.value[0]]}`)}<br/><b>${format(p.value[2], d.unit)}</b>`},
        grid: {left: side, right: 8, top: 4, bottom: 62},
        xAxis: category({axisLine: {show: false}, axisLabel: {...text, hideOverlap: true}}),
        yAxis: {type: 'category', data: d.rowLabels, inverse: true, axisTick: {show: false}, axisLine: {show: false}, axisLabel: {...text, width: side - 12, overflow: 'truncate'}},
        visualMap: {min: from, max: to, orient: 'horizontal', left: 'center', bottom: 0, itemWidth: 10, itemHeight: 120, calculable: false, text: [format(to, d.unit, true), format(from, d.unit, true)], textStyle: text, inRange: {color: crosses ? [t.below, t.middle, t.high] : [t.low, t.high]}},
        series: [{type: 'heatmap', itemStyle: {borderColor: t.surface, borderWidth: 2, borderRadius: 3}, label: {show: roomy, fontFamily: FONT, fontSize: 12, formatter: (p: {value: number[]}) => format(p.value[2], d.unit, true)},
          data: (d.cells ?? []).flatMap((row, y) => row.map((v, x) => ({value: [x, y, v], label: {color: inkOn(paint(v))}})))}]};
    }
    case 'radar': {
      const series = d.series ?? [];
      return {...base, ...legend(series.map(s => s.name)), tooltip: {...base.tooltip, trigger: 'item', valueFormatter: (v: number) => format(v, d.unit)},
        radar: {indicator: labels.map(name => ({name, max: d.max, min: 0})), center: ['50%', series.length > 1 ? '56%' : '52%'], radius: width < 420 ? '54%' : '66%', splitNumber: 5, splitArea: {show: false},
          axisName: {...text, color: t.ink, width: width < 420 ? 74 : 130, overflow: 'break'}, splitLine: {lineStyle: {color: t.grid}}, axisLine: {lineStyle: {color: t.grid}}},
        series: [{type: 'radar', symbol: 'circle', symbolSize: 8, lineStyle: {width: 2}, areaStyle: {opacity: 0.1}, itemStyle: {borderColor: t.surface, borderWidth: 2}, data: series.map(s => ({name: s.name, value: s.values}))}]};
    }
    default: {
      const percent = d.variant === 'percent';
      const series = percent ? shares(d.series ?? []) : d.series ?? [];
      const unit = percent ? '%' : d.unit;
      const isLine = d.kind === 'line';
      const cat = category(isLine ? {boundaryGap: false} : d.horizontal ? {inverse: true, axisLabel: {...text, width: 180, overflow: 'break'}} : {});
      const val = value(unit, percent ? {max: 100, interval: 25} : {});
      const capped = !isLine && series.length === 1 && labels.length <= 8 && !stacked;
      return {...base, ...legend(series.map(s => s.name)), grid: {left: 8, right: isLine ? 64 : 24, top: series.length > 1 ? 40 : 20, bottom: 8, containLabel: true},
        tooltip: {...base.tooltip, trigger: 'axis', axisPointer: {type: isLine ? 'line' : 'shadow'}}, xAxis: d.horizontal ? val : cat, yAxis: d.horizontal ? cat : val,
        series: series.map(s => isLine ? line(s, unit) : bar(s, unit, capped ? {label: {show: true, position: d.horizontal ? 'right' : 'top', color: t.ink, formatter: (p: {value: number}) => format(p.value, d.unit, true)}} : {}))};
    }
  }
}

/** Each series as its share of the total at every label. */
const shares = (series: Series[]): Series[] => series.map(s => ({...s, values: s.values.map((v, i) => { const all = series.reduce((sum, x) => sum + (x.values[i] ?? 0), 0); return v == null ? null : all ? Math.round((v / all) * 1000) / 10 : 0; })}));

/** The same figures as rows, so nobody has to read them off the picture. */
function rows(d: ChartData): {head: string[]; body: string[][]} {
  if (d.kind === 'scatter') return {head: [d.xLabel || 'X', d.yLabel || 'Y'], body: (d.points ?? []).flatMap(p => p.points.map(q => q.map(n => format(n))))};
  if (d.kind === 'heatmap') return {head: ['', ...(d.labels ?? [])], body: (d.rowLabels ?? []).map((l, y) => [l, ...(d.cells?.[y] ?? []).map(v => format(v, d.unit))])};
  if (d.kind === 'gauge') return {head: ['', 'Figure'], body: ([['Now', d.value], ['Target', d.target]] as [string, number | undefined][]).flatMap(([l, v]) => (v == null ? [] : [[l, format(v, d.unit)]]))};
  const cols: [Series, string | undefined][] = d.kind === 'combo'
    ? [...(d.bars ?? []).map(s => [s, d.unit] as [Series, string | undefined]), ...(d.lines ?? []).map(s => [s, d.lineUnit] as [Series, string | undefined])]
    : (d.series ?? [{name: 'Value', values: d.values ?? []}]).map(s => [s, d.unit]);
  return {head: ['', ...cols.map(([s]) => s.name)], body: (d.labels ?? []).map((l, i) => [l, ...cols.map(([s, u]) => (s.values[i] == null ? '' : format(s.values[i], u)))])};
}

export function DataTable({head, body}: {head: string[]; body: string[][]}) {
  return (
    <div className="table-scroll">
      <table>
        <thead><tr>{head.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr></thead>
        <tbody>{body.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={/^[−-]?[$€£₹¥]?\d[\d,.]*%?$/.test(c) ? 'num' : ''}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/** A half circle from min to max, with a mark at the target. It does not say good or bad: for some figures lower is better. */
function Dial({d}: {d: ChartData}) {
  const min = d.min ?? 0, max = d.max ?? 100, value = d.value ?? min;
  const at = (v: number) => Math.min(1, Math.max(0, (v - min) / (max - min || 1)));
  const spot = (share: number, r: number) => { const a = Math.PI * (1 - share); return [130 + r * Math.cos(a), 122 - r * Math.sin(a)]; };
  const arc = 'M30 122A100 100 0 0 1 230 122';
  const mark = d.target == null ? null : [spot(at(d.target), 88), spot(at(d.target), 112)];
  const words = `${format(value, d.unit)}${d.target == null ? '' : `, target ${format(d.target, d.unit)}`}, on a scale from ${format(min, d.unit)} to ${format(max, d.unit)}`;
  return (
    <div className="dial">
      <svg viewBox="0 0 260 146" role="img" aria-label={words}>
        <path className="track" d={arc} />
        {at(value) > 0 && <path className="fill" d={arc} pathLength={100} strokeDasharray={`${at(value) * 100} 200`} />}
        {mark && <line x1={mark[0][0]} y1={mark[0][1]} x2={mark[1][0]} y2={mark[1][1]} />}
        <text className="now" x="130" y="112" textAnchor="middle">{format(value, d.unit)}</text>
        <text x="30" y="142" textAnchor="middle">{format(min, d.unit, true)}</text>
        <text x="230" y="142" textAnchor="middle">{format(max, d.unit, true)}</text>
        {d.target != null && <text x="130" y="134" textAnchor="middle">Target {format(d.target, d.unit)}</text>}
      </svg>
    </div>
  );
}

/** What to show while figures are on their way, missing or broken. Nothing when they are ready. */
export function notReady(status: unknown, empty = 'No figures to show.') {
  if (!status || status === 'ready') return null;
  return <p className="chart-state" role="status">{{loading: 'Loading figures…', empty, error: 'These figures could not be loaded.'}[String(status)] ?? String(status)}</p>;
}

export function Chart({title, status, data}: {title?: string; status?: string; data: ChartData}) {
  const host = useRef<HTMLDivElement>(null);
  const isDark = useDark();
  const [table, setTable] = useState(false);
  const key = JSON.stringify(data);
  const ready = !status || status === 'ready';
  useEffect(() => {
    if (!host.current || table || !ready) return;
    const chart = echarts.init(host.current, null, {renderer: 'svg'});
    const draw = () => chart.setOption(options(data, isDark ? DARK : LIGHT, chart.getWidth(), chart.getHeight()), true);
    draw();
    let size = `${chart.getWidth()}x${chart.getHeight()}`;
    const watch = new ResizeObserver(() => {
      chart.resize();
      const now = `${chart.getWidth()}x${chart.getHeight()}`;
      if (now !== size) { size = now; draw(); }
    });
    watch.observe(host.current);
    return () => (watch.disconnect(), chart.dispose());
  }, [key, isDark, table, ready]);
  if (!ready) return notReady(status);
  return (
    <figure className="chart">
      <figcaption>
        <h2>{title}</h2>
        <button type="button" className="quiet" onClick={() => setTable(!table)}>{table ? 'Show chart' : 'Show figures'}</button>
      </figcaption>
      {table ? <DataTable {...rows(data)} /> : data.kind === 'gauge' ? <Dial d={data} /> : <div ref={host} className="chart-plot" role="img" aria-label={`${title ?? 'Chart'}. Use Show figures to read the values.`} />}
      {data.kind === 'radar' && !table && data.max != null && <p className="caption">The centre is 0 and the outer edge is {format(data.max, data.unit)}.</p>}
    </figure>
  );
}
