import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, MessageSquareText, RefreshCw } from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import RiskBadge from '../components/RiskBadge';
import ShapChart from '../components/ShapChart';
import FactVsModelBanner from '../components/FactVsModelBanner';
import { ErrorBanner, LoadingState } from '../components/StateViews';
import { formatCurrency, formatDate, formatPct } from '../utils/formatters';

export default function SupplierDetailPage() {
  const { id } = useParams();
  const [scoring, setScoring] = useState(false);

  const detail = useApi(() => api.getSupplier(id), [id]);
  const explanation = useApi(() => api.explainSupplier(id, false), [id]);
  const impact = useApi(() => api.supplierImpact(id), [id]);

  const handleRescore = async () => {
    setScoring(true);
    try {
      await api.predictSupplier(id);
      await Promise.all([detail.refetch(), explanation.refetch()]);
    } finally {
      setScoring(false);
    }
  };

  if (detail.loading) return <LoadingState label="Loading supplier profile & SHAP drivers..." />;
  if (detail.error) return <ErrorBanner message={detail.error} onRetry={detail.refetch} />;

  const { supplier, disruption_history } = detail.data;
  const exp = explanation.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/suppliers" className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Suppliers
          </Link>
          <div className="mt-1 flex items-center gap-3">
            <h1 className="text-xl font-semibold text-slate-900">{supplier.name}</h1>
            <RiskBadge category={supplier.latest_risk_category} />
          </div>
          <p className="text-xs text-slate-500">
            {supplier.code} · {supplier.category} · {supplier.country} ({supplier.region}) · Tier {supplier.tier}
          </p>
        </div>
        <div className="flex gap-2">
          <Link to={`/disruptions?supplierId=${supplier.id}`} className="btn-secondary">
            <MessageSquareText className="h-3.5 w-3.5" /> Ask RAG Intel
          </Link>
          <button onClick={handleRescore} disabled={scoring} className="btn-primary">
            <RefreshCw className={`h-3.5 w-3.5 ${scoring ? 'animate-spin' : ''}`} />
            {scoring ? 'Scoring...' : 'Recompute Prediction'}
          </button>
        </div>
      </div>

      {/* Operational Facts Summary */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {[
          ['Risk Score (ML)', formatPct(supplier.latest_risk_probability)],
          ['Lead Time', `${supplier.lead_time_days} d`],
          ['Avg Delay', `${supplier.avg_delivery_delay_days} d`],
          ['On-Time Rate', formatPct(supplier.on_time_delivery_rate, 0)],
          ['Past Disruptions', supplier.historical_disruptions],
          ['Annual Spend', formatCurrency(supplier.annual_spend_usd)],
        ].map(([label, val]) => (
          <div key={label} className="card p-4">
            <p className="text-[11px] uppercase tracking-wider text-slate-500">{label}</p>
            <p className="mt-1 text-lg font-semibold text-slate-900">{val}</p>
          </div>
        ))}
      </div>

      {/* SHAP Explainability Card */}
      <div className="card space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">SHAP Local Risk Explanation</h2>
            <p className="text-xs text-slate-500">
              {exp
                ? `Model: ${exp.model_version} · Base log-odds: ${exp.base_value} · Red increases risk, green reduces risk.`
                : 'Computing feature-level explanations...'}
            </p>
          </div>
        </div>

        <FactVsModelBanner kind="model">
          These probabilities and SHAP bars come from a trained ML classifier estimating 90-day disruption risk.
          They describe statistical associations — verify against the historical event log below.
        </FactVsModelBanner>

        {explanation.error ? (
          <ErrorBanner message={explanation.error} onRetry={explanation.refetch} />
        ) : (
          <ShapChart contributions={exp?.contributions || []} />
        )}
      </div>

      {/* Impact & Verified Disruption History */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900">Downstream Blast Radius</h2>
          {impact.data ? (
            <div className="mt-3 space-y-3 text-xs">
              <div className="flex justify-between rounded-lg bg-slate-50 p-3">
                <span className="text-slate-600">Blast Radius Score</span>
                <span className="font-semibold text-slate-900">{impact.data.blast_radius_score} / 100</span>
              </div>
              <div className="flex justify-between rounded-lg bg-slate-50 p-3">
                <span className="text-slate-600">Revenue at Risk</span>
                <span className="font-semibold text-slate-900">{formatCurrency(impact.data.total_revenue_at_risk_usd)}</span>
              </div>
              <div className="flex justify-between rounded-lg bg-slate-50 p-3">
                <span className="text-slate-600">Single Point of Failure?</span>
                <span className={`font-semibold ${impact.data.is_single_point_of_failure ? 'text-red-700' : 'text-emerald-700'}`}>
                  {impact.data.is_single_point_of_failure ? 'Yes — No Backup' : 'No'}
                </span>
              </div>
              <div>
                <p className="font-medium text-slate-700">Affected Production Units</p>
                <p className="mt-1 text-slate-500">
                  {impact.data.affected_units.length ? impact.data.affected_units.join(', ') : 'None mapped'}
                </p>
              </div>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-500">Loading dependency impact...</p>
          )}
        </div>

        <div className="card space-y-3 p-5">
          <h2 className="text-sm font-semibold text-slate-900">Verified Disruption History</h2>
          <FactVsModelBanner kind="fact">
            Recorded operational events from internal audits and trade bulletins.
          </FactVsModelBanner>
          {disruption_history.length === 0 ? (
            <p className="py-4 text-xs text-slate-500">No verified disruption events logged for this supplier.</p>
          ) : (
            <div className="space-y-3">
              {disruption_history.map((e) => (
                <div key={e.id} className="rounded-lg border border-slate-200 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-slate-900">{e.title}</p>
                    <RiskBadge category={e.severity} />
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{e.description}</p>
                  <p className="mt-1 text-[11px] text-slate-400">
                    {formatDate(e.occurred_at)} · {e.source_name}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
