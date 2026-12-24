import React from 'react';
import { Info } from 'lucide-react';

/**
 * Clearly separates statistical ML predictions from verified documentary facts.
 */
export default function FactVsModelBanner({ kind = 'model', children }) {
  const isModel = kind === 'model';
  return (
    <div
      className={`flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-xs ${
        isModel
          ? 'border-amber-200 bg-amber-50/70 text-amber-900'
          : 'border-emerald-200 bg-emerald-50/70 text-emerald-900'
      }`}
    >
      <Info className="mt-0.5 h-4 w-4 shrink-0" />
      <div>
        <span className="font-semibold">
          {isModel ? 'Model Prediction (Statistical Estimate): ' : 'Verified Record / Source Evidence: '}
        </span>
        {children}
      </div>
    </div>
  );
}
