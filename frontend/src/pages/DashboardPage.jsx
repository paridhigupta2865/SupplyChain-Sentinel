import React from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Boxes,
  Factory,
  RefreshCw,
  ShoppingBag,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import StatCard from '../components/StatCard';
import RiskBadge from '../components/RiskBadge';
import { ErrorBanner, LoadingState } from '../components/StateViews';
import { formatCurrency, formatPct, INVENTORY_STATUS_META, RISK_COLORS } from '../utils/formatters';

export default function DashboardPage() {
  const { data, loading, error, refetch } = useApi(() => api.dashboardOverview(), []);

  if (loading) return <LoadingState label="Aggregating supply chain telemetry..." />;
  if (error) return <ErrorBanner message={error} onRetry={refetch} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Supply Chain Dashboard</h1>
          <p className="text-xs text-slate-500">
            Live operational health computed from PostgreSQL records and persisted ML risk scores.
          </p>
        </div>
        <button onClick={refetch} className="btn-secondary">
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Health Score"
          value={`${data.health_score}/100`}
          subtitle="Composite risk, delay & stockout score"
          icon={Activity}
          accent={data.health_score >= 75 ? 'emerald' : data.health_score >= 55 ? 'amber' : 'red'}
        />
        <StatCard
          title="Total Suppliers"
          value={data.total_suppliers}
          subtitle={`${data.high_risk_suppliers} high / critical risk`}
          icon={Factory}
          accent={data.high_risk_suppliers > 0 ? 'red' : 'emerald'}
        />
        <StatCard
          title="Active Orders"
          value={data.active_orders}
          subtitle={`${data.delayed_orders} delayed shipments`}
          icon={ShoppingBag}
          accent={data.delayed_orders > 0 ? 'amber' : 'slate'}
        />
        <StatCard
          title="Inventory Value"
          value={formatCurrency(data.inventory_value_usd)}
          subtitle={`${data.stockout_risk_items} stockout risk · ${data.overstock_items} overstock`}
          icon={Boxes}
          accent={data.stockout_risk_items > 0 ? 'red' : 'emerald'}
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <h2 className="text-sm font-semibold text-slate-900">Disruption Trend & Estimated Risk</h2>
          <p className="text-xs text-slate-500">Monthly verified disruption count vs composite risk baseline.</p>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.risk_trends} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748b' }} />
                <YAxis tick={{ fontSize: 11, fill: '#64748b' }} allowDecimals={false} />
                <Tooltip contentStyle={{ borderRadius: 8, borderColor: '#e2e8f0', fontSize: 12 }} />
                <Area
                  type="monotone"
                  dataKey="disruption_count"
                  name="Verified Disruptions"
                  stroke="#0f172a"
                  fill="#cbd5e1"
                  fillOpacity={0.5}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900">Supplier Risk Distribution</h2>
          <p className="text-xs text-slate-500">Latest ML risk tier per active supplier.</p>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.risk_distribution} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                <XAxis dataKey="category" tick={{ fontSize: 11, fill: '#64748b' }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} />
                <Tooltip contentStyle={{ borderRadius: 8, borderColor: '#e2e8f0', fontSize: 12 }} />
                <Bar dataKey="count" radius={[5, 5, 0, 0]}>
                  {data.risk_distribution.map((b, i) => (
                    <Cell key={i} fill={(RISK_COLORS[b.category] || RISK_COLORS.unscored).hex} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Bottom Row: High Risk Table + Inventory Distribution & Alerts */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="card overflow-hidden lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Highest-Risk Suppliers</h2>
              <p className="text-xs text-slate-500">Model-predicted disruption probability (click to inspect SHAP).</p>
            </div>
            <Link to="/suppliers" className="text-xs font-medium text-slate-700 hover:underline">
              View all →
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">Supplier</th>
                  <th className="px-4 py-3">Region</th>
                  <th className="px-4 py-3">Avg Delay</th>
                  <th className="px-4 py-3">Risk Score</th>
                  <th className="px-4 py-3">Tier</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.top_risky_suppliers.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <Link to={`/suppliers/${s.id}`} className="font-medium text-slate-900 hover:underline">
                        {s.name}
                      </Link>
                      <p className="text-[11px] text-slate-500">
                        {s.code} · {s.category}
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">{s.region}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">{s.avg_delivery_delay_days} d</td>
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-800">
                      {formatPct(s.risk_probability)}
                    </td>
                    <td className="px-4 py-3">
                      <RiskBadge category={s.risk_category} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="space-y-5">
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-slate-900">Inventory Health</h2>
            <div className="mt-3 space-y-2.5">
              {data.inventory_distribution.map((b) => {
                const meta = INVENTORY_STATUS_META[b.status] || INVENTORY_STATUS_META.healthy;
                return (
                  <div key={b.status} className="flex items-center justify-between text-xs">
                    <span className="flex items-center gap-2 text-slate-700">
                      <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: meta.hex }} />
                      {meta.label}
                    </span>
                    <span className="font-semibold text-slate-900">{b.count} SKUs</span>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="card p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <AlertTriangle className="h-4 w-4 text-amber-600" /> Recent Alerts
            </h2>
            <div className="mt-3 space-y-3">
              {data.recent_alerts.slice(0, 5).map((a) => (
                <div key={a.id} className="border-b border-slate-100 pb-2.5 last:border-0 last:pb-0">
                  <p className="text-xs font-medium text-slate-800">{a.title}</p>
                  <p className="mt-0.5 text-[11px] text-slate-500">{a.subtitle}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
