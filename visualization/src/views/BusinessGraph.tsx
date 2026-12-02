import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import dagre from '@dagrejs/dagre';
import {
  Background,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
  type ReactFlowInstance,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { AlertCircle, Eye, EyeOff, Focus, RefreshCw, ZoomIn, ZoomOut } from 'lucide-react';

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api';
const DEFAULT_QUERY = '光互联';

interface GraphNode {
  id: string;
  label: string;
  type: string;
  properties?: Record<string, unknown>;
}

interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  label?: string;
  evidence?: string;
  source_ids?: string[];
}

interface SourceItem {
  id: string;
  title: string;
  url: string;
  published_at?: string;
  text?: string;
}

interface SecurityItem {
  symbol: string;
  name: string;
  company_id?: string;
}

interface BusinessGraphResponse {
  as_of?: string;
  nodes?: GraphNode[];
  edges?: GraphEdge[];
  sources?: SourceItem[];
  securities?: SecurityItem[];
  requested_count?: number;
  unmapped_symbols?: string[];
  truncated?: boolean;
}

interface BusinessNodeData extends Record<string, unknown> {
  label: string;
  type: string;
  active: boolean;
  compact: boolean;
}

type BusinessFlowNode = Node<BusinessNodeData, 'business'>;

const NODE_SIZE: Record<string, { width: number; height: number }> = {
  Company: { width: 188, height: 58 },
  Product: { width: 170, height: 52 },
  Industry: { width: 142, height: 46 },
};

const COMPACT_NODE_SIZE: Record<string, { width: number; height: number }> = {
  Company: { width: 144, height: 50 },
  Product: { width: 132, height: 44 },
  Industry: { width: 104, height: 38 },
};

function nodeSize(type: string, compact = false) {
  const sizes = compact ? COMPACT_NODE_SIZE : NODE_SIZE;
  return sizes[type] ?? sizes.Product;
}

const TYPE_LABEL: Record<string, string> = {
  Company: '公司',
  Product: '产品 / 业务',
  Industry: '行业',
};

const EDGE_LABEL: Record<string, string> = {
  PRODUCES: '提供产品',
  BELONGS_TO: '所属产业',
};

class GraphRequestError extends Error {
  status: number;

  constructor(message: string, status = 0) {
    super(message);
    this.name = 'GraphRequestError';
    this.status = status;
  }
}

async function requestGraph<T>(path: string): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(`${API_BASE}${path}`, { headers: { Accept: 'application/json' }, signal: controller.signal });
    const text = await response.text();
    let body: unknown = null;
    if (text) {
      try {
        body = JSON.parse(text);
      } catch {
        body = text;
      }
    }
    if (!response.ok) {
      const record = body && typeof body === 'object' ? body as Record<string, unknown> : null;
      const detail = record?.detail ?? record?.error ?? record?.message;
      const message = Array.isArray(detail)
        ? detail.map((item) => typeof item === 'string' ? item : JSON.stringify(item)).join('；')
        : typeof detail === 'string' ? detail : `图谱接口返回 ${response.status}`;
      throw new GraphRequestError(message, response.status);
    }
    return body as T;
  } catch (error) {
    if (error instanceof GraphRequestError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') throw new GraphRequestError('图谱请求超时。');
    throw new GraphRequestError('无法连接图谱接口，请确认后端已启动。');
  } finally {
    window.clearTimeout(timer);
  }
}

const BusinessNodeView = memo(function BusinessNodeView({ data, selected }: NodeProps<BusinessFlowNode>) {
  const size = nodeSize(data.type, data.compact);
  return (
    <div
      className={`business-graph-node business-graph-node-${data.type.toLowerCase()}${selected || data.active ? ' active' : ''}`}
      style={{ width: size.width, height: size.height }}
      title={data.label}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <Handle type="source" position={Position.Right} isConnectable={false} />
      <span>{TYPE_LABEL[data.type] ?? data.type}</span>
      <strong>{data.label}</strong>
    </div>
  );
});

const nodeTypes = { business: BusinessNodeView };

function edgeLabel(edge: GraphEdge): string {
  return EDGE_LABEL[edge.type] ?? edge.label ?? edge.type;
}

function buildPositions(nodes: GraphNode[], edges: GraphEdge[], compact: boolean) {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({
    rankdir: 'LR',
    ranksep: compact ? 34 : 96,
    nodesep: compact ? 16 : 30,
    edgesep: compact ? 10 : 16,
    marginx: compact ? 8 : 20,
    marginy: compact ? 8 : 20,
    acyclicer: 'greedy',
    ranker: 'network-simplex',
  });
  graph.setDefaultEdgeLabel(() => ({}));
  const byId = new Map(nodes.map((node) => [node.id, node]));
  nodes.forEach((node) => {
    const size = nodeSize(node.type, compact);
    graph.setNode(node.id, { width: size.width, height: size.height });
  });
  edges.forEach((edge) => {
    const source = byId.get(edge.source);
    const target = byId.get(edge.target);
    if (!source || !target) return;
    const rank = (type: string) => type === 'Company' ? 0 : type === 'Industry' ? 2 : 1;
    const sourceRank = rank(source.type);
    const targetRank = rank(target.type);
    const a = sourceRank <= targetRank ? source.id : target.id;
    const b = sourceRank <= targetRank ? target.id : source.id;
    graph.setEdge(a, b, { minlen: Math.max(1, Math.abs(targetRank - sourceRank)), weight: 6 });
  });
  dagre.layout(graph);
  const positions = new Map<string, { x: number; y: number }>();
  nodes.forEach((node) => {
    const point = graph.node(node.id);
    const size = nodeSize(node.type, compact);
    positions.set(node.id, { x: point.x - size.width / 2, y: point.y - size.height / 2 });
  });
  return positions;
}

export default function BusinessGraph({
  symbols,
  query,
}: {
  symbols?: string[];
  query?: string;
}) {
  const [showIndustry, setShowIndustry] = useState(false);
  const [selection, setSelection] = useState<{ kind: 'node' | 'edge'; id: string } | null>(null);
  const [flow, setFlow] = useState<ReactFlowInstance<BusinessFlowNode, Edge> | null>(null);
  const [viewportWidth, setViewportWidth] = useState(() => (
    typeof window === 'undefined' ? 1024 : window.innerWidth
  ));
  const graphRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const compact = viewportWidth <= 640;
  const requestedSymbols = (symbols ?? []).filter(Boolean);
  const useSymbols = requestedSymbols.length >= 1;
  const effectiveQuery = useSymbols ? '' : (query?.trim() || DEFAULT_QUERY);
  const requestKey = useSymbols
    ? `symbols:${[...requestedSymbols].sort().join(',')}`
    : `query:${effectiveQuery}`;

  const graphQuery = useQuery({
    queryKey: ['business-graph', requestKey],
    queryFn: () => {
      const params = new URLSearchParams();
      if (useSymbols) params.set('symbols', requestedSymbols.join(','));
      else params.set('query', effectiveQuery);
      return requestGraph<BusinessGraphResponse>(`/stocks/graph?${params.toString()}`);
    },
    staleTime: 60000,
    retry: 1,
  });

  const rawNodes = useMemo(() => {
    const map = new Map<string, GraphNode>();
    (graphQuery.data?.nodes ?? []).forEach((node) => {
      if (!node?.id || !node.label) return;
      if (!map.has(node.id)) map.set(node.id, node);
    });
    return [...map.values()];
  }, [graphQuery.data]);

  const rawEdges = useMemo(() => {
    const map = new Map<string, GraphEdge>();
    (graphQuery.data?.edges ?? []).forEach((edge) => {
      if (!edge?.id || !edge.source || !edge.target) return;
      if (!map.has(edge.id)) map.set(edge.id, edge);
    });
    return [...map.values()];
  }, [graphQuery.data]);

  const filtered = useMemo(() => {
    const nodes = showIndustry ? rawNodes : rawNodes.filter((node) => node.type !== 'Industry');
    const ids = new Set(nodes.map((node) => node.id));
    const edges = rawEdges.filter((edge) => ids.has(edge.source) && ids.has(edge.target));
    return { nodes, edges };
  }, [rawNodes, rawEdges, showIndustry]);

  const layout = useMemo(() => buildPositions(filtered.nodes, filtered.edges, compact), [filtered, compact]);
  const structureKey = filtered.nodes.map((node) => node.id).join('|') + '>' + filtered.edges.map((edge) => edge.id).join('|');

  const flowNodes: BusinessFlowNode[] = useMemo(() => filtered.nodes.map((node) => {
    const size = nodeSize(node.type, compact);
    const active = selection?.kind === 'node' && selection.id === node.id;
    return {
      id: node.id,
      type: 'business',
      position: layout.get(node.id) ?? { x: 0, y: 0 },
      data: {
        label: graphQuery.data?.securities?.find((security) => security.company_id === node.id)?.name ?? node.label,
        type: node.type,
        active,
        compact,
      },
      selected: active,
      draggable: false,
      connectable: false,
      deletable: false,
      style: { width: size.width, height: size.height },
      ariaLabel: `${TYPE_LABEL[node.type] ?? node.type}：${node.label}`,
    };
  }), [filtered.nodes, layout, selection, compact, graphQuery.data?.securities]);

  const flowEdges: Edge[] = useMemo(() => filtered.edges.map((edge, index) => {
    const active = selection?.kind === 'edge' && selection.id === edge.id;
    const connected = selection?.kind === 'node' && (edge.source === selection.id || edge.target === selection.id);
    const showLabel = active || connected || (!compact && index < 8);
    const color = active || connected ? '#9a6b24' : '#80909e';
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: 'smoothstep',
      label: showLabel ? edgeLabel(edge) : undefined,
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 18, height: 18 },
      style: { stroke: color, strokeWidth: active ? 2.3 : 1.4, opacity: selection && !active && !connected ? 0.45 : 1 },
      labelStyle: { fill: active || connected ? '#76551f' : '#667788', fontSize: 13, fontWeight: active || connected ? 600 : 400 },
      labelBgStyle: { fill: '#ffffff', fillOpacity: 0.96 },
      labelBgPadding: [5, 3],
      labelBgBorderRadius: 3,
      interactionWidth: 22,
      ariaLabel: edgeLabel(edge),
    };
  }), [filtered.edges, selection, compact]);

  useEffect(() => {
    if (!flow || !structureKey || !graphRef.current) return;
    const timer = window.setTimeout(() => {
      void flow.fitView({ padding: compact ? 0.08 : 0.16, duration: 220 });
    }, 220);
    return () => window.clearTimeout(timer);
  }, [flow, structureKey, compact, viewportWidth]);

  const selectedEdge = selection?.kind === 'edge' ? rawEdges.find((edge) => edge.id === selection.id) : undefined;
  const selectedNode = selection?.kind === 'node' ? rawNodes.find((node) => node.id === selection.id) : undefined;
  const relatedEdges = selectedNode
    ? rawEdges.filter((edge) => edge.source === selectedNode.id || edge.target === selectedNode.id)
    : selectedEdge ? [selectedEdge] : [];
  const sourceMap = new Map((graphQuery.data?.sources ?? []).map((source) => [source.id, source]));
  const companyNodes = rawNodes.filter((node) => node.type === 'Company').length;
  const securities = graphQuery.data?.securities ?? [];
  const targetCount = graphQuery.data?.requested_count ?? (useSymbols ? requestedSymbols.length : securities.length);
  const unmappedSymbols = graphQuery.data?.unmapped_symbols ?? [];
  const unmappedCount = unmappedSymbols.length;
  const mappedCount = Math.max(0, targetCount - unmappedCount);
  const hiddenByLimit = Math.max(0, mappedCount - 12);
  const withoutRelations = Math.max(0, Math.min(mappedCount, 12) - companyNodes);
  const partial = targetCount > companyNodes;
  const nonCompanyCount = filtered.nodes.filter((node) => node.type !== 'Company').length;
  const canvasHeight = compact
    ? Math.max(360, Math.min(560, nonCompanyCount * 64 + 80))
    : Math.max(460, Math.min(800, nonCompanyCount * 82 + 60));
  const errorText = graphQuery.isError && graphQuery.error instanceof Error
    ? graphQuery.error.message
    : '图谱数据加载失败，请稍后重试。';

  return (
    <section className="business-graph-panel">
      <header className="business-graph-head">
        <div>
          <span className="business-graph-kicker">公司—业务图谱</span>
          <h2>公司、产品与产业关系</h2>
          <p>
            {useSymbols ? `已选 ${requestedSymbols.length} 家公司` : `业务：${effectiveQuery}`}
            {graphQuery.data?.as_of ? ` · 研究日期 ${graphQuery.data.as_of.slice(0, 10)}` : ''}
            {targetCount ? ` · 图谱展示 ${companyNodes}/${targetCount} 家` : ''}
            {unmappedCount ? ` · 无映射 ${unmappedCount} 家` : ''}
          </p>
        </div>
        <div className="business-graph-actions">
          <button type="button" className={showIndustry ? 'active' : ''} onClick={() => { setShowIndustry((value) => !value); setSelection(null); }}>
            {showIndustry ? <Eye size={15} /> : <EyeOff size={15} />} 行业
          </button>
          <button type="button" onClick={() => flow?.zoomIn({ duration: 160 })} aria-label="放大"><ZoomIn size={15} /></button>
          <button type="button" onClick={() => flow?.zoomOut({ duration: 160 })} aria-label="缩小"><ZoomOut size={15} /></button>
          <button type="button" onClick={() => flow?.fitView({ padding: compact ? 0.08 : 0.16, duration: 200 })} aria-label="适合画布"><Focus size={15} /></button>
        </div>
      </header>

      {graphQuery.isLoading ? (
        <div className="business-graph-state"><RefreshCw size={16} className="business-graph-spin" /> 正在读取图谱…</div>
      ) : graphQuery.isError ? (
        <div className="business-graph-state error"><AlertCircle size={18} /><span>{errorText}</span><button type="button" onClick={() => graphQuery.refetch()}><RefreshCw size={14} /> 重试</button></div>
      ) : !filtered.nodes.length ? (
        <div className="business-graph-state">
          <AlertCircle size={18} />
          <span>
            没有可显示的公司—产品关系。可以切换业务词或选择更多公司。
            {targetCount ? ` 当前请求 ${targetCount} 家，图谱返回 ${companyNodes} 家有关系公司。` : ''}
            {unmappedCount ? ` 无公司映射：${unmappedSymbols.join('、')}。` : ''}
          </span>
        </div>
      ) : (
        <div className="business-graph-layout">
          <div className="business-graph-canvas" ref={graphRef} style={{ height: canvasHeight }}>
            <ReactFlow<BusinessFlowNode, Edge>
              nodes={flowNodes}
              edges={flowEdges}
              nodeTypes={nodeTypes}
              onInit={setFlow}
              fitView
              fitViewOptions={{ padding: compact ? 0.08 : 0.16 }}
              minZoom={0.35}
              maxZoom={1.8}
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable
              onNodeClick={(_, node) => setSelection({ kind: 'node', id: node.id })}
              onEdgeClick={(_, edge) => setSelection({ kind: 'edge', id: edge.id })}
              onPaneClick={() => setSelection(null)}
              ariaLabelConfig={{ 'node.a11yDescription.default': '选择节点查看关系证据', 'edge.a11yDescription.default': '选择关系查看原文' }}
            >
              <Background gap={24} size={1} color="#e5e9ee" />
            </ReactFlow>
          </div>
          <aside className="business-graph-evidence" aria-live="polite">
            <div className="business-graph-evidence-head">
              <span>关系证据</span>
              {selection ? <button type="button" onClick={() => setSelection(null)}>清除</button> : null}
            </div>
            {!selection ? (
              <p className="business-graph-hint">点击公司、产品或关系线，查看原文与来源日期。</p>
            ) : (
              <>
                <div className="business-graph-selected">
                  <span>{selection.kind === 'edge' ? '关系' : '节点'}</span>
                  <strong>
                    {selectedEdge
                      ? edgeLabel(selectedEdge)
                      : selectedNode
                        ? selectedNode.label
                        : selection.id}
                  </strong>
                  {selectedNode ? <small>{TYPE_LABEL[selectedNode.type] ?? selectedNode.type}</small> : null}
                </div>
                <div className="business-graph-evidence-list">
                  {relatedEdges.length ? relatedEdges.map((edge) => {
                    const sourceItems = (edge.source_ids ?? []).map((id) => sourceMap.get(id)).filter(Boolean) as SourceItem[];
                    return (
                      <div className="business-graph-evidence-item" key={edge.id}>
                        <div className="business-graph-evidence-title">
                          <span>{edgeLabel(edge)}</span>
                          <small>{edge.source_ids?.length ?? 0} 条来源</small>
                        </div>
                        {edge.evidence ? <blockquote>{edge.evidence}</blockquote> : <p className="business-graph-hint">该关系暂无原文摘录。</p>}
                        {sourceItems.map((source) => (
                          <div className="business-graph-source" key={source.id}>
                            <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
                            <span>{source.published_at ? source.published_at.slice(0, 10) : '日期未知'}</span>
                          </div>
                        ))}
                      </div>
                    );
                  }) : <p className="business-graph-hint">没有可显示的关系证据。</p>}
                </div>
              </>
            )}
            {partial ? (
              <p className="business-graph-warning">
                部分覆盖：图谱展示 {companyNodes}/{targetCount} 家。
                {hiddenByLimit ? ` 接口每次最多展示前 12 家，另有 ${hiddenByLimit} 家已请求但未绘制。` : ''}
                {withoutRelations ? ` ${withoutRelations} 家已映射公司暂无已审核业务关系。` : ''}
              </p>
            ) : null}
            {unmappedCount ? <p className="business-graph-warning">无公司映射：{unmappedSymbols.join('、')}。</p> : null}
            {graphQuery.data?.truncated ? <p className="business-graph-warning">接口结果已截断，当前图谱只包含已返回的节点和关系。</p> : null}
          </aside>
        </div>
      )}
    </section>
  );
}
