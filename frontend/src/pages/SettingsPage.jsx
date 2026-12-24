import React from 'react';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import { useAuth } from '../hooks/useAuth';
import { ErrorBanner, LoadingState } from '../components/StateViews';

export default function SettingsPage() {
  const { user } = useAuth();
  const health = useApi(() => api.health(), []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Settings & System Status</h1>
        <p className="text-xs text-slate-500">Verify live connectivity to PostgreSQL, ML artifacts, and RAG LLM configuration.</p>
      </div>

      <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900">Account Profile</h2>
          <dl className="mt-4 space-y-2.5 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Name</dt>
              <dd className="font-medium text-slate-900">{user?.full_name}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Email</dt>
              <dd className="font-medium text-slate-900">{user?.email}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Role</dt>
              <dd className="font-medium uppercase text-slate-900">{user?.role}</dd>
            </div>
          </dl>
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900">Backend Diagnostics</h2>
          {health.loading ? (
            <LoadingState label="Checking API health..." />
          ) : health.error ? (
            <ErrorBanner message={health.error} onRetry={health.refetch} />
          ) : (
            <dl className="mt-4 space-y-2.5 text-xs">
              <div className="flex justify-between">
                <dt className="text-slate-500">API Status</dt>
                <dd className="font-semibold uppercase text-emerald-700">{health.data.status}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Database</dt>
                <dd className="font-medium text-slate-900">{health.data.database}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">ML Model Loaded</dt>
                <dd className={`font-medium ${health.data.ml_model_loaded ? 'text-emerald-700' : 'text-amber-700'}`}>
                  {health.data.ml_model_loaded ? 'Yes' : 'No — run app.ml.train'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">LLM Provider</dt>
                <dd className="font-mono text-slate-900">{health.data.llm_provider}</dd>
              </div>
            </dl>
          )}
        </div>
      </div>
    </div>
  );
}
