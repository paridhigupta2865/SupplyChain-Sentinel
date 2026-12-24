import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import DependencyGraph from '../components/DependencyGraph';
import FactVsModelBanner from '../components/FactVsModelBanner';
import { ErrorBanner, LoadingState } from '../components/StateViews';
import { formatCurrency } from '../utils/formatters';

export default function RiskAnalysisPage() {
  const navigate = useNavigate();
  const metrics = useApi(() => api.mlMetrics(), []);
  const graph = useApi(() => api.dependencyGraph(), []);

  if (metrics.loading || graph.loading) return <LoadingState label="Loading ML evaluation & dependency graph..." />;
  if (metrics.error) return <ErrorBanner message={metrics.error} onRetry={metrics.refetch} />;

  const m = metrics.data || {};
  const comparison = m.model_comparison || [];
  const selected = comparison.find((c) => c.model === m.selected_model);
  const globalShap = (m.global_shap_importance || []).slice(0, 10);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Risk Analysis & Dependency Network</h1>
        <p className="text-xs text-slate-500">
          Model evaluation benchmarks, global SHAP feature importance, and single-point-of-failure analysis.
        </p>
      </div>

      <FactVsModelBanner kind="model">
        Evaluation metrics are loaded directly from <code>models/metrics.json</code> produced by offline training on a
        clearly labelled synthetic dataset. Never treat synthetic metrics as live production performance.
      </FactVsModelBanner>

      {/* Model comparison + global SHAP */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900">Baseline vs XGBoost Comparison</h2>
          <p className="text-xs text-slate-500">
            Selected model: <span className="font-semibold text-slate-800">{m.selected_model || 'untrained'}</span>
          </p>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Model</th>
                  <th className="px-3 py-2">ROC-AUC</th>
                  <th className="px-3 py-2">Precision</th>
                  <th className="px-3 py-2">Recall</th>
                  <th className="px-3 py-2">F1</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {comparison.map((row) => (
                  <tr key={row.model} className={row.model === m.selected_model ? 'bg-slate-50 font-semibold' : ''}>
                    <td className="px-3 py-2.5 capitalize">{row.model.replaceAll('_', ' ')}</td>
                    <td className="px-3 py-2.5 font-mono">{row.roc_auc.toFixed(3)}</td>
                    <td className="px-3 py-2.5 font-mono">{row.precision.toFixed(3)}</td>
                    <td className="px-3 py-2.5 font-mono">{row.recall.toFixed(3)}</td>
                    <td className="px-3 py-2.5 font-mono">{row.f1_score.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selected?.confusion_matrix && (
            <div className="mt-5">
              <p className="text-xs font-medium text-slate-700">Held-Out Confusion Matrix ({selected.model})</p>
              <div className="mt-2 grid max-w-xs grid-cols-2 gap-2 text-center text-xs">
                <div className="rounded-lg bg-emerald-50 p-3 text-emerald-800">
                  <p className="font-mono text-base font-semibold">{selected.confusion_matrix.tn}</p>
                  <p className="text-[10px]">True Neg</p>
                </div>
                <div className="rounded-lg bg-amber-50 p-3 text-amber-800">
                  <p className="font-mono text-base font-semibold">{selected.confusion_matrix.fp}</p>
                  <p className="text-[10px]">False Pos</p>
                </div>
                <div className="rounded-lg bg-red-50 p-3 text-red-800">
                  <p className="font-mono text-base font-semibold">{selected.confusion_matrix.fn}</p>
                  <p className="text-[10px]">False Neg</p>
                </div>
                <div className="rounded-lg bg-slate-900 p-3 text-white">
                  <p className="font-mono text-base font-semibold">{selected.confusion_matrix.tp}</p>
                  <p className="text-[10px] text-slate-300">True Pos</p>
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900">Global SHAP Feature Importance</h2>
          <p className="text-xs text-slate-500">Mean absolute SHAP contribution across held-out test suppliers.</p>
          <div className="mt-4 h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={globalShap} layout="vertical" margin={{ top: 4, right: 16, left: 16, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
                <XAxis type="number" tick={{ fontSize: 11, fill: '#64748b' }} />
                <YAxis type="category" dataKey="display_name" width={160} tick={{ fontSize: 11, fill: '#334155' }} />
                <Tooltip contentStyle={{ borderRadius: 8, borderColor: '#e2e8f0', fontSize: 12 }} />
                <Bar dataKey="mean_abs_shap" name="Mean |SHAP|" fill="#1e293b" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Dependency Graph */}
      <div className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Supplier Dependency Network</h2>
            <p className="text-xs text-slate-500">
              Red-bordered nodes denote single points of failure (no backup supplier). Click any supplier to inspect details.
            </p>
          </div>
        </div>
        <div className="mt-4">
          <DependencyGraph
            graph={graph.data}
            onSelectSupplier={(sid) => sid && navigate(`/suppliers/${sid}`)}
          />
        </div>

        {graph.data?.critical_suppliers?.length > 0 && (
          <div className="mt-5 border-t border-slate-200 pt-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Critical Suppliers & Single Points of Failure
            </h3>
            <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {graph.data.critical_suppliers.slice(0, 6).map((c) => (
                <button
                  key={c.supplier_id}
                  onClick={() => navigate(`/suppliers/${c.supplier_id}`)}
                  className="rounded-lg border border-slate-200 p-3 text-left transition hover:bg-slate-50"
                >
                  <p className="text-xs font-semibold text-slate-900">{c.name}</p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {c.region} · {c.dependent_count} downstream link(s)
                  </p>
                  <p className="mt-1 text-[11px] font-medium text-red-700">
                    {formatCurrency(c.revenue_at_risk_usd)} at risk {c.is_single_point_of_failure ? '· SPOF' : ''}
                  </p>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
