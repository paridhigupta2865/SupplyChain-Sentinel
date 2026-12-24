import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Plus, RefreshCw, Search } from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import RiskBadge from '../components/RiskBadge';
import { EmptyState, ErrorBanner, LoadingState } from '../components/StateViews';
import { formatCurrency, formatPct } from '../utils/formatters';

export default function SuppliersPage() {
  const [searchParams] = useSearchParams();
  const [search, setSearch] = useState(searchParams.get('search') || '');
  const [region, setRegion] = useState('');
  const [riskCategory, setRiskCategory] = useState('');
  const [page, setPage] = useState(1);
  const [scoring, setScoring] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [formError, setFormError] = useState('');
  const [newSup, setNewSup] = useState({
    code: '',
    name: '',
    category: 'Semiconductors',
    country: '',
    region: 'APAC',
    tier: 1,
    lead_time_days: 21,
    avg_delivery_delay_days: 2,
    on_time_delivery_rate: 0.9,
    historical_disruptions: 1,
    financial_stability_score: 72,
    dependency_score: 0.45,
    backup_supplier_available: true,
    single_source: false,
    annual_spend_usd: 350000,
  });

  const { data, loading, error, refetch } = useApi(
    () => api.listSuppliers({ page, page_size: 10, search, region, risk_category: riskCategory }),
    [page, search, region, riskCategory]
  );

  const handleBatchScore = async () => {
    setScoring(true);
    try {
      await api.batchScoreSuppliers();
      await refetch();
    } finally {
      setScoring(false);
    }
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setFormError('');
    try {
      await api.createSupplier({
        ...newSup,
        tier: Number(newSup.tier),
        lead_time_days: Number(newSup.lead_time_days),
        avg_delivery_delay_days: Number(newSup.avg_delivery_delay_days),
        on_time_delivery_rate: Number(newSup.on_time_delivery_rate),
        historical_disruptions: Number(newSup.historical_disruptions),
        financial_stability_score: Number(newSup.financial_stability_score),
        dependency_score: Number(newSup.dependency_score),
        annual_spend_usd: Number(newSup.annual_spend_usd),
      });
      setShowAdd(false);
      setNewSup({ ...newSup, code: '', name: '', country: '' });
      refetch();
    } catch (err) {
      setFormError(err.message);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Suppliers</h1>
          <p className="text-xs text-slate-500">Manage supplier profiles, operational metrics, and ML risk scoring.</p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={handleBatchScore} disabled={scoring} className="btn-secondary">
            <RefreshCw className={`h-3.5 w-3.5 ${scoring ? 'animate-spin' : ''}`} />
            {scoring ? 'Scoring...' : 'Re-score All'}
          </button>
          <button onClick={() => setShowAdd((s) => !s)} className="btn-primary">
            <Plus className="h-4 w-4" /> Add Supplier
          </button>
        </div>
      </div>

      {showAdd && (
        <form onSubmit={handleCreate} className="card space-y-4 p-5">
          <h2 className="text-sm font-semibold text-slate-900">New Supplier Profile</h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            <input required placeholder="Code (e.g. SUP-099)" className="input-field" value={newSup.code} onChange={(e) => setNewSup({ ...newSup, code: e.target.value })} />
            <input required placeholder="Supplier Name" className="input-field" value={newSup.name} onChange={(e) => setNewSup({ ...newSup, name: e.target.value })} />
            <input required placeholder="Country" className="input-field" value={newSup.country} onChange={(e) => setNewSup({ ...newSup, country: e.target.value })} />
            <select className="input-field" value={newSup.region} onChange={(e) => setNewSup({ ...newSup, region: e.target.value })}>
              {['APAC', 'Europe', 'North America', 'Latin America', 'Middle East & Africa'].map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
            <input type="number" placeholder="Lead Time (days)" className="input-field" value={newSup.lead_time_days} onChange={(e) => setNewSup({ ...newSup, lead_time_days: e.target.value })} />
            <input type="number" step="0.1" placeholder="Avg Delay (days)" className="input-field" value={newSup.avg_delivery_delay_days} onChange={(e) => setNewSup({ ...newSup, avg_delivery_delay_days: e.target.value })} />
            <input type="number" step="0.01" min="0" max="1" placeholder="Dependency (0-1)" className="input-field" value={newSup.dependency_score} onChange={(e) => setNewSup({ ...newSup, dependency_score: e.target.value })} />
            <input type="number" placeholder="Annual Spend USD" className="input-field" value={newSup.annual_spend_usd} onChange={(e) => setNewSup({ ...newSup, annual_spend_usd: e.target.value })} />
          </div>
          {formError && <p className="text-xs text-red-600">{formError}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setShowAdd(false)} className="btn-secondary">Cancel</button>
            <button type="submit" className="btn-primary">Save Supplier</button>
          </div>
        </form>
      )}

      {/* Filters */}
      <div className="card flex flex-wrap items-center gap-3 p-4">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Filter by name, code, country..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            className="input-field pl-9"
          />
        </div>
        <select className="input-field w-44" value={region} onChange={(e) => { setRegion(e.target.value); setPage(1); }}>
          <option value="">All Regions</option>
          {['APAC', 'Europe', 'North America', 'Latin America', 'Middle East & Africa'].map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
        <select className="input-field w-40" value={riskCategory} onChange={(e) => { setRiskCategory(e.target.value); setPage(1); }}>
          <option value="">All Risk Tiers</option>
          {['critical', 'high', 'medium', 'low'].map((r) => (
            <option key={r} value={r}>{r.toUpperCase()}</option>
          ))}
        </select>
      </div>

      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorBanner message={error} onRetry={refetch} />
      ) : !data?.items?.length ? (
        <EmptyState title="No matching suppliers" description="Adjust your search or region filters, or add a new supplier record." />
      ) : (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">Supplier</th>
                  <th className="px-4 py-3">Region</th>
                  <th className="px-4 py-3">Lead Time</th>
                  <th className="px-4 py-3">OTD</th>
                  <th className="px-4 py-3">Spend</th>
                  <th className="px-4 py-3">Risk Score</th>
                  <th className="px-4 py-3">Tier</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <Link to={`/suppliers/${s.id}`} className="font-medium text-slate-900 hover:underline">
                        {s.name}
                      </Link>
                      <p className="text-[11px] text-slate-500">
                        {s.code} · {s.category} {s.single_source ? '· Single Source' : ''}
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">{s.region} ({s.country})</td>
                    <td className="px-4 py-3 text-xs text-slate-600">{s.lead_time_days} d</td>
                    <td className="px-4 py-3 text-xs text-slate-600">{formatPct(s.on_time_delivery_rate, 0)}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">{formatCurrency(s.annual_spend_usd)}</td>
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {s.latest_risk_probability !== null ? formatPct(s.latest_risk_probability) : '—'}
                    </td>
                    <td className="px-4 py-3"><RiskBadge category={s.latest_risk_category} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs text-slate-600">
            <span>Showing page {data.page} of {data.total_pages} ({data.total} total)</span>
            <div className="flex gap-2">
              <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="btn-secondary px-3 py-1 text-xs">Prev</button>
              <button disabled={page >= data.total_pages} onClick={() => setPage((p) => p + 1)} className="btn-secondary px-3 py-1 text-xs">Next</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
