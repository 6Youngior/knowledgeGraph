import { memo, useEffect, useMemo, useRef, useState } from 'react';
import dagre from '@dagrejs/dagre';
import {
  Background, Controls, Handle, Position, ReactFlow, type Edge, type Node, type NodeProps, type ReactFlowInstance,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { ArrowUpRight, Building2, CircuitBoard, FileText, Network } from 'lucide-react';
import type { ForecastGraph, ForecastPrediction, ForecastSource, GraphEdge, GraphNode } from '../types';
import { formatDate } from '../lib/format';
import { relationLabel, typeLabel } from '../lib/palette';
import { formatForecastPercent } from './ForecastChart';

const WIDTH = 154;
const HEIGHT = 52;
const MAX_EDGES = 9;
const BUSINESS_TYPES = new Set(['Industry', 'Product', 'Business', 'Segment', 'Activity']);

type EvidenceFlowNode = Node<{ label: string; caption: string; category: string; vertical: boolean }, 'forecastEvidence'>;

const EvidenceFlowCard = memo(function EvidenceFlowCard({ data }: NodeProps<EvidenceFlowNode>) {
  const Icon = data.category === 'business' ? CircuitBoard : Building2;
  return (
    <div className={'forecast-flow-node ' + data.category} title={data.label}>
      <Handle type="target" position={data.vertical ? Position.Top : Position.Left} isConnectable={false} />
      <div className="forecast-flow-glyph"><Icon size={17} aria-hidden="true" /></div>
      <div className="forecast-flow-label"><span>{data.caption}</span><strong>{data.label}</strong></div>
      <Handle type="source" position={data.vertical ? Position.Bottom : Position.Right} isConnectable={false} />
    </div>
  );
});
const NODE_TYPES = { forecastEvidence: EvidenceFlowCard };

function dataDay(value?: string | null): string | null {
  const day = value?.slice(0, 10);
  return day && /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : null;
}

function ticker(value: unknown): string {
  return String(value ?? '').split('.')[0];
}

function focusGraph(graph: ForecastGraph | undefined, prediction: ForecastPrediction, asOf: string) {
  const nodes = new Map((graph?.nodes ?? []).map((node) => [node.id, node]));
  const sources = new Map((graph?.sources ?? []).filter((source) => {
    const date = dataDay(source.published_at);
    return !date || date <= asOf;
  }).map((source) => [source.id, source]));
  const edges = (graph?.edges ?? []).filter((edge) => {
    const date = dataDay(edge.disclosed_at);
    return nodes.has(edge.source) && nodes.has(edge.target) && (!date || date <= asOf);
  });
  const code = ticker(prediction.symbol);
  const anchorIds = new Set([...nodes.values()].filter((node) => {
    const properties = node.properties;
    return (code && [properties?.symbol, properties?.ticker, properties?.code].some((value) => ticker(value) === code))
      || node.label === prediction.name || node.aliases?.includes(prediction.name)
      || [node.id, node.label].some((value) => value.includes(prediction.symbol));
  }).map((node) => node.id));

  // Keep the selected company, up to five direct facts, and other companies
  // linked to those same products. Never turn an unlinked company into a peer.
  const chosen = new Map<string, GraphEdge>();
  const relevant = (edge: GraphEdge) => anchorIds.has(edge.source) || anchorIds.has(edge.target);
  const hasBusiness = (edge: GraphEdge) => [edge.source, edge.target].some((id) => BUSINESS_TYPES.has(nodes.get(id)?.type ?? ''));
  const direct = edges.filter(relevant).sort((a, b) => Number(hasBusiness(b)) - Number(hasBusiness(a))).slice(0, 5);
  const business = new Set<string>();
  direct.forEach((edge) => {
    chosen.set(edge.id, edge);
    for (const id of [edge.source, edge.target]) {
      if (BUSINESS_TYPES.has(nodes.get(id)?.type ?? '')) business.add(id);
    }
  });
  if (business.size) {
    for (const edge of edges) {
      if (chosen.size >= MAX_EDGES) break;
      if ([edge.source, edge.target].some((id) => business.has(id))) chosen.set(edge.id, edge);
    }
  }
  const picked = [...chosen.values()];
  const endpoints = new Set(picked.flatMap((edge) => [edge.source, edge.target]));
  return {
    nodes: [...nodes.values()].filter((node) => endpoints.has(node.id)),
    edges: picked,
    sources,
    anchorIds,
    labels: nodes,
  };
}

function toFlowNodes(nodes: GraphNode[], edges: GraphEdge[], anchorIds: Set<string>, vertical: boolean): EvidenceFlowNode[] {
  if (!nodes.length) return [];
  const layout = new dagre.graphlib.Graph({ multigraph: true }).setDefaultEdgeLabel(() => ({}));
  layout.setGraph({ rankdir: vertical ? 'TB' : 'LR', ranksep: vertical ? 35 : 71, nodesep: 15, marginx: 0, marginy: 0 });
  for (const node of nodes) layout.setNode(node.id, { width: WIDTH, height: HEIGHT });
  for (const edge of edges) layout.setEdge(edge.source, edge.target, {}, edge.id);
  dagre.layout(layout);
  return nodes.map((node) => {
    const position = layout.node(node.id);
    return {
      id: node.id,
      type: 'forecastEvidence',
      position: { x: position.x - WIDTH / 2, y: position.y - HEIGHT / 2 },
      data: {
        label: node.label,
        caption: typeLabel(node.type),
        category: anchorIds.has(node.id) ? 'focus' : BUSINESS_TYPES.has(node.type) ? 'business' : 'company',
        vertical,
      },
      width: WIDTH,
      height: HEIGHT,
      draggable: false,
      connectable: false,
      selectable: false,
    };
  });
}

function safeUrl(value?: string | null): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : undefined;
  } catch {
    return undefined;
  }
}

function SourceLink({ source }: { source: ForecastSource }) {
  const href = safeUrl(source.url);
  return (
    <li className="forecast-evidence-source">
      <span>{formatDate(source.published_at)}{source.page ? ' · 第 ' + source.page + ' 页' : ''}</span>
      {href ? (
        <a href={href} target="_blank" rel="noreferrer">
          {source.title}<ArrowUpRight size={13} aria-hidden="true" />
        </a>
      ) : <strong>{source.title}</strong>}
    </li>
  );
}

export function ForecastEvidence({ graph, prediction, asOf, scoped = false }: {
  graph?: ForecastGraph;
  prediction: ForecastPrediction;
  asOf: string;
  scoped?: boolean;
}) {
  const [edgeId, setEdgeId] = useState('');
  const [vertical, setVertical] = useState(false);
  const canvas = useRef<HTMLDivElement>(null);
  const flow = useRef<ReactFlowInstance<EvidenceFlowNode, Edge> | null>(null);
  const focus = useMemo(() => focusGraph(graph, prediction, asOf), [graph, prediction, asOf]);
  const relation = focus.edges.find((edge) => edge.id === edgeId) ?? focus.edges[0];
  const displayEdges = useMemo(() => focus.edges.map((edge) => {
    const sourceIsBusiness = BUSINESS_TYPES.has(focus.labels.get(edge.source)?.type ?? '');
    const targetIsBusiness = BUSINESS_TYPES.has(focus.labels.get(edge.target)?.type ?? '');
    if ((focus.anchorIds.has(edge.target) && sourceIsBusiness) ||
        (!focus.anchorIds.has(edge.source) && targetIsBusiness)) {
      return { ...edge, source: edge.target, target: edge.source };
    }
    return edge;
  }), [focus]);
  const flowNodes = useMemo(() => toFlowNodes(focus.nodes, displayEdges, focus.anchorIds, vertical), [focus, displayEdges, vertical]);
  const hasGraph = !!focus.edges.length;
  useEffect(() => {
    const element = canvas.current;
    if (!element || !hasGraph) return;
    let frame = 0;
    const observer = new ResizeObserver(() => {
      window.cancelAnimationFrame(frame);
      setVertical(element.clientWidth <= 535);
      frame = window.requestAnimationFrame(() => { void flow.current?.fitView({ padding: 0.15 }); });
    });
    observer.observe(element);
    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [hasGraph]);
  const flowEdges: Edge[] = displayEdges.map((edge, index) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    type: 'smoothstep',
    selectable: true,
    focusable: true,
    selected: edge.id === relation?.id,
    interactionWidth: 23,
    className: edge.id === relation?.id ? 'forecast-flow-edge-active' : 'forecast-flow-edge',
    ariaLabel: [focus.labels.get(focus.edges[index].source)?.label, relationLabel(edge.type, edge.label), focus.labels.get(focus.edges[index].target)?.label].join(' · '),
  }));
  const sources = (relation?.source_ids ?? []).map((id) => focus.sources.get(id)).filter((source): source is ForecastSource => !!source);
  const quote = (relation?.evidence ?? sources[0]?.text)?.replace(/\s+/g, ' ').trim();
  const peerNames = prediction.peer_examples?.map((symbol) => {
    const node = [...focus.labels.values()].find((entry) => (entry.properties?.symbol ?? entry.properties?.ticker) === symbol);
    return node?.label ?? symbol;
  });
  return (
    <section className="forecast-panel forecast-evidence" aria-labelledby="forecast-graph-title">
      <div className="forecast-panel-head">
        <div>
          <h2 id="forecast-graph-title" tabIndex={-1}>业务图谱</h2>
          <p>{prediction.name}{scoped ? '的业务披露' : '及其同行'} · 截至 <time dateTime={asOf}>{asOf}</time></p>
        </div>
        {typeof prediction.peer_count === 'number' && prediction.peer_count > 0 ? (
        <div className="forecast-peer-stats">
          <div>
            <span>{scoped ? '模型纳入同行' : '业务同行'}</span>
            <strong title={peerNames?.join('、')}>{prediction.peer_count}<small> 家</small></strong>
          </div>
          <div>
            <span>同行近 5 日均值</span>
            <strong>{formatForecastPercent(prediction.peer_return_5d_pct)}</strong>
          </div>
          <div>
            <span>同行近 20 日均值</span>
            <strong>{formatForecastPercent(prediction.peer_return_20d_pct)}</strong>
          </div>
        </div>
        ) : null}
      </div>
      {focus.edges.length && relation ? (
        <>
          <div ref={canvas} className="forecast-flow" role="region" aria-label="公司与业务关系图">
            <ReactFlow
              key={Number(vertical) + ':' + focus.nodes.map(({ id }) => id).join('|')}
              nodes={flowNodes}
              edges={flowEdges}
              nodeTypes={NODE_TYPES}
              onInit={(instance) => { flow.current = instance; }}
              fitView
              fitViewOptions={{ padding: 0.15 }}
              minZoom={0.27}
              maxZoom={1.65}
              nodesDraggable={false}
              nodesConnectable={false}
              zoomOnScroll={false}
              zoomOnDoubleClick={false}
              preventScrolling={false}
              panOnDrag
              attributionPosition="bottom-left"
              onEdgeClick={(_, edge) => setEdgeId(edge.id)}
              onSelectionChange={({ edges }) => { if (edges[0]) setEdgeId(edges[0].id); }}
            >
              <Background gap={18} size={1.2} color="#ced5c7" />
              <Controls position="top-left" showInteractive={false} />
            </ReactFlow>
          </div>
          <div className="forecast-evidence-readout">
            <h3><FileText size={16} aria-hidden="true" />财报原文</h3>
            <select id="forecast-relation-picker" aria-label="关系证据" value={relation.id} onChange={(event) => setEdgeId(event.target.value)}>
              {focus.edges.map((edge) => (
                <option value={edge.id} key={edge.id}>
                  {focus.labels.get(edge.source)?.label} · {relationLabel(edge.type, edge.label)} · {focus.labels.get(edge.target)?.label}
                </option>
              ))}
            </select>
            {relation.disclosed_at ? <p className="forecast-evidence-date">披露于 <time dateTime={relation.disclosed_at}>{formatDate(relation.disclosed_at)}</time></p> : null}
            {quote ? (
              <div className="forecast-evidence-quote">
                {quote.length > 180 ? (
                  <details>
                    <summary>{quote.slice(0, 180)}…</summary>
                    <blockquote>{quote}</blockquote>
                  </details>
                ) : <blockquote>{quote}</blockquote>}
              </div>
            ) : <p className="forecast-evidence-date">该关系暂无可显示的摘录。</p>}
            {sources.length ? <ul>{sources.map((source) => <SourceLink key={source.id} source={source} />)}</ul> : null}
          </div>
        </>
      ) : (
        <div className="forecast-empty forecast-evidence-empty">
          <Network size={24} aria-hidden="true" />
          <p>这个交易日没有已核对的业务关系。</p>
        </div>
      )}
    </section>
  );
}
