import React from 'react';
import { AlertTriangle, Inbox } from 'lucide-react';

export function LoadingState({ label = 'Loading live data...' }) {
  return (
    <div className="card flex flex-col items-center justify-center p-12 text-center">
      <div className="h-7 w-7 animate-spin rounded-full border-2 border-slate-200 border-t-slate-800" />
      <p className="mt-3 text-sm text-slate-500">{label}</p>
    </div>
  );
}

export function ErrorBanner({ message, onRetry }) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-xl border border-red-200 bg-red-50 p-4 text-red-800">
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
        <div>
          <p className="text-sm font-medium">Unable to complete request</p>
          <p className="mt-0.5 text-xs text-red-700">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button onClick={onRetry} className="rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100">
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="card flex flex-col items-center justify-center p-10 text-center">
      <div className="rounded-full bg-slate-100 p-3 text-slate-500">
        <Inbox className="h-5 w-5" />
      </div>
      <h3 className="mt-3 text-sm font-semibold text-slate-800">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-500">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
