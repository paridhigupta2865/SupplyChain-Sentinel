/**
 * Shared design tokens & formatting utilities.
 * Keeps risk colours consistent across tables, badges, charts, and SVG graphs.
 */

export const RISK_COLORS = {
  low: { text: 'text-emerald-700', bg: 'bg-emerald-50', border: 'border-emerald-200', hex: '#059669' },
  medium: { text: 'text-amber-700', bg: 'bg-amber-50', border: 'border-amber-200', hex: '#d97706' },
  high: { text: 'text-orange-700', bg: 'bg-orange-50', border: 'border-orange-200', hex: '#ea580c' },
  critical: { text: 'text-red-700', bg: 'bg-red-50', border: 'border-red-200', hex: '#dc2626' },
  unscored: { text: 'text-slate-600', bg: 'bg-slate-100', border: 'border-slate-200', hex: '#64748b' },
};

export const INVENTORY_STATUS_META = {
  healthy: { label: 'Healthy', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200', hex: '#059669' },
  low_stock: { label: 'Low Stock', cls: 'bg-amber-50 text-amber-700 border-amber-200', hex: '#d97706' },
  stockout_risk: { label: 'Stockout Risk', cls: 'bg-red-50 text-red-700 border-red-200', hex: '#dc2626' },
  overstock: { label: 'Overstock', cls: 'bg-slate-100 text-slate-700 border-slate-300', hex: '#475569' },
};

export function formatCurrency(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '$0';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 0,
  }).format(Number(value));
}

export function formatPct(value, decimals = 1) {
  if (value === null || value === undefined) return '—';
  return `${(Number(value) * 100).toFixed(decimals)}%`;
}

export function formatDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
}
