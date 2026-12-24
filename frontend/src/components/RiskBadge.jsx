import React from 'react';
import { RISK_COLORS } from '../utils/formatters';

export default function RiskBadge({ category }) {
  const key = (category || 'unscored').toLowerCase();
  const style = RISK_COLORS[key] || RISK_COLORS.unscored;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${style.bg} ${style.text} ${style.border}`}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: style.hex }} />
      {key}
    </span>
  );
}
