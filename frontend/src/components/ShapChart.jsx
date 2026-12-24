import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

/**
 * Diverging horizontal bar chart showing local SHAP contributions.
 * Positive SHAP (red) pushes risk probability UP; negative SHAP (green) reduces risk.
 */
export default function ShapChart({ contributions = [] }) {
  if (!contributions.length) {
    return (
      <p className="py-6 text-center text-xs text-slate-500">
        No SHAP feature attributions available yet. Trigger a risk prediction to compute explanations.
      </p>
    );
  }

  const data = contributions.map((c) => ({
    name: c.display_name,
    shap: c.shap_value,
    value: c.feature_value,
    direction: c.direction,
  }));

  return (
    <div className="h-72 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 8, right: 24, left: 20, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
          <XAxis type="number" tick={{ fontSize: 11, fill: '#64748b' }} />
          <YAxis
            type="category"
            dataKey="name"
            width={165}
            tick={{ fontSize: 11, fill: '#334155' }}
          />
          <ReferenceLine x={0} stroke="#475569" />
          <Tooltip
            formatter={(val, _name, item) => [
              `${val >= 0 ? '+' : ''}${val} log-odds (val: ${item.payload.value})`,
              'SHAP Impact',
            ]}
            contentStyle={{ borderRadius: 8, borderColor: '#e2e8f0', fontSize: 12 }}
          />
          <Bar dataKey="shap" radius={[0, 4, 4, 0]}>
            {data.map((entry, idx) => (
              <Cell key={idx} fill={entry.shap >= 0 ? '#dc2626' : '#059669'} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
