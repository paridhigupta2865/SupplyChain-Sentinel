import React, { useMemo } from 'react';
import { RISK_COLORS } from '../utils/formatters';

/**
 * Clean, zero-dependency layered SVG supplier dependency graph.
 * Columns: Tier 3/2 suppliers -> Tier 1 suppliers -> Internal Production Units.
 */
export default function DependencyGraph({ graph, onSelectSupplier }) {
  const layout = useMemo(() => {
    if (!graph?.nodes?.length) return { positioned: [], edges: [] };

    const col0 = graph.nodes.filter((n) => n.node_type === 'supplier' && n.tier >= 2);
    const col1 = graph.nodes.filter((n) => n.node_type === 'supplier' && n.tier === 1);
    const col2 = graph.nodes.filter((n) => n.node_type === 'unit');
    const cols = [col0, col1, col2];
    const xPositions = [130, 450, 770];

    const maxRows = Math.max(...cols.map((c) => c.length), 1);
    const height = Math.max(420, maxRows * 68 + 60);
    const map = {};
    const positioned = [];

    cols.forEach((col, ci) => {
      const gap = height / (col.length + 1);
      col.forEach((node, ri) => {
        const p = { ...node, x: xPositions[ci], y: gap * (ri + 1) };
        map[node.id] = p;
        positioned.push(p);
      });
    });

    const edges = (graph.edges || [])
      .filter((e) => map[e.source] && map[e.target])
      .map((e) => ({
        ...e,
        x1: map[e.source].x + 86,
        y1: map[e.source].y,
        x2: map[e.target].x - 86,
        y2: map[e.target].y,
      }));

    return { positioned, edges, height };
  }, [graph]);

  if (!layout.positioned.length) {
    return <p className="py-8 text-center text-xs text-slate-500">No supplier dependency edges configured.</p>;
  }

  const edgeColor = (crit) => {
    if (crit === 'critical') return '#dc2626';
    if (crit === 'high') return '#ea580c';
    if (crit === 'medium') return '#d97706';
    return '#94a3b8';
  };

  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 900 ${layout.height}`} className="w-full min-w-[720px]">
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#64748b" />
          </marker>
        </defs>

        <text x="130" y="24" textAnchor="middle" className="fill-slate-500 text-[11px] font-semibold">
          SUB-TIER (TIER 2 / 3)
        </text>
        <text x="450" y="24" textAnchor="middle" className="fill-slate-500 text-[11px] font-semibold">
          DIRECT SUPPLIERS (TIER 1)
        </text>
        <text x="770" y="24" textAnchor="middle" className="fill-slate-500 text-[11px] font-semibold">
          INTERNAL OPERATIONS
        </text>

        {layout.edges.map((e) => (
          <path
            key={e.id}
            d={`M ${e.x1} ${e.y1} C ${(e.x1 + e.x2) / 2} ${e.y1}, ${(e.x1 + e.x2) / 2} ${e.y2}, ${e.x2} ${e.y2}`}
            fill="none"
            stroke={edgeColor(e.criticality)}
            strokeWidth={e.criticality === 'critical' ? 2.5 : 1.5}
            strokeOpacity="0.65"
            markerEnd="url(#arrow)"
          />
        ))}

        {layout.positioned.map((node) => {
          const isUnit = node.node_type === 'unit';
          const riskHex = isUnit
            ? '#0f172a'
            : (RISK_COLORS[node.risk_category] || RISK_COLORS.unscored).hex;
          return (
            <g
              key={node.id}
              transform={`translate(${node.x - 86}, ${node.y - 22})`}
              className={!isUnit ? 'cursor-pointer' : ''}
              onClick={() => !isUnit && onSelectSupplier?.(node.supplier_id)}
            >
              <rect
                width="172"
                height="44"
                rx="8"
                fill={isUnit ? '#0f172a' : '#ffffff'}
                stroke={node.is_single_point_of_failure ? '#dc2626' : '#cbd5e1'}
                strokeWidth={node.is_single_point_of_failure ? 2 : 1}
              />
              {!isUnit && <rect width="5" height="44" rx="2" fill={riskHex} />}
              <text
                x="14"
                y="19"
                className={`text-[11px] font-medium ${isUnit ? 'fill-white' : 'fill-slate-800'}`}
              >
                {node.label.length > 22 ? `${node.label.slice(0, 21)}…` : node.label}
              </text>
              <text
                x="14"
                y="34"
                className={`text-[9px] ${isUnit ? 'fill-slate-300' : 'fill-slate-500'}`}
              >
                {isUnit
                  ? 'Production / Hub'
                  : node.is_single_point_of_failure
                  ? 'SPOF · Single Source'
                  : `${(node.risk_category || 'unscored').toUpperCase()} risk`}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
