import React, { useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle } from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import { ErrorBanner, LoadingState } from '../components/StateViews';
import { formatCurrency, INVENTORY_STATUS_META } from '../utils/formatters';

export default function InventoryPage() {
  const [statusFilter, setStatusFilter] = useState('');
  const [selectedItemId, setSelectedItemId] = useState(null);

  const inv = useApi(() => api.listInventory({ page: 1, page_size: 40, status: statusFilter }), [statusFilter]);
  const anomalies = useApi(() => api.inventoryAnomalies(), []);

  const activeId = selectedItemId || inv.data?.items?.[0]?.id;
  const forecast = useApi(
    () => (activeId ? api.itemForecast(activeId, 14) : Promise.resolve(null)),
    [activeId]
  );

  if (inv.loading) return <LoadingState label="Loading inventory intelligence..." />;
  if (inv.error) return <ErrorBanner message={inv.error} onRetry={inv.refetch} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Inventory Intelligence</h1>
          <p className="text-xs text-slate-500">Stockout/overstock monitoring, movement anomaly detection, and demand forecasting.</p>
        </div>
        <select
          className="input-field w-44"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All Stock Statuses</option>
          <option value="stockout_risk">Stockout Risk</option>
          <option value="low_stock">Low Stock</option>
          <option value="overstock">Overstock</option>
          <option value="healthy">Healthy</option>
        </select>
      </div>

      {/* Forecast & Anomalies */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                14-Day Demand Forecast {forecast.data ? `— ${forecast.data.sku}` : ''}
              </h2>
              <p className="text-xs text-slate-500">
                {forecast.data
                  ? `Method: ${forecast.data.method.replaceAll('_', ' ')} · Projected stockout: ${
                      forecast.data.projected_stockout_day
                        ? `Day ${forecast.data.projected_stockout_day}`
                        : 'None in 14d window'
                    }`
                  : 'Select an SKU below to inspect forecast.'}
              </p>
            </div>
          </div>
          <div className="mt-4 h-64">
            {forecast.data ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={forecast.data.points} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="period_label" tick={{ fontSize: 11, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                  <Tooltip contentStyle={{ borderRadius: 8, borderColor: '#e2e8f0', fontSize: 12 }} />
                  <Line type="monotone" dataKey="actual" name="Actual Outbound" stroke="#0f172a" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="forecast" name="Forecast Demand" stroke="#d97706" strokeDasharray="5 4" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <p className="py-20 text-center text-xs text-slate-400">Loading forecast series...</p>
            )}
          </div>
        </div>

        <div className="card p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <AlertCircle className="h-4 w-4 text-red-600" /> Movement Anomalies
          </h2>
          <p className="text-xs text-slate-500">Outlier consumption spikes (|z-score| ≥ 2.4).</p>
          <div className="mt-3 max-h-60 space-y-2.5 overflow-y-auto">
            {(anomalies.data || []).length === 0 ? (
              <p className="py-6 text-xs text-slate-500">No unusual movement anomalies detected.</p>
            ) : (
              anomalies.data.slice(0, 8).map((a) => (
                <button
                  key={a.movement_id}
                  onClick={() => setSelectedItemId(a.item_id)}
                  className="w-full rounded-lg border border-slate-200 p-2.5 text-left transition hover:bg-slate-50"
                >
                  <div className="flex justify-between text-xs font-medium text-slate-900">
                    <span>{a.sku}</span>
                    <span className="font-mono text-red-700">z = {a.z_score}</span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {a.quantity} units vs {a.baseline_mean} avg ({a.movement_date})
                  </p>
                </button>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Inventory Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-5 py-3">SKU / Item</th>
                <th className="px-4 py-3">Supplier</th>
                <th className="px-4 py-3">On Hand</th>
                <th className="px-4 py-3">Reorder Pt</th>
                <th className="px-4 py-3">Days Cover</th>
                <th className="px-4 py-3">Value</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {inv.data.items.map((item) => {
                const meta = INVENTORY_STATUS_META[item.status] || INVENTORY_STATUS_META.healthy;
                return (
                  <tr
                    key={item.id}
                    onClick={() => setSelectedItemId(item.id)}
                    className={`cursor-pointer hover:bg-slate-50 ${activeId === item.id ? 'bg-slate-50' : ''}`}
                  >
                    <td className="px-5 py-3">
                      <p className="font-medium text-slate-900">{item.name}</p>
                      <p className="text-[11px] text-slate-500">{item.sku} · {item.warehouse}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">{item.supplier_name}</td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-800">{item.current_stock}</td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-500">{item.reorder_point}</td>
                    <td className="px-4 py-3 text-xs text-slate-700">{item.days_of_cover ?? '—'} d</td>
                    <td className="px-4 py-3 text-xs text-slate-700">{formatCurrency(item.stock_value_usd)}</td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${meta.cls}`}>
                        {meta.label}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
