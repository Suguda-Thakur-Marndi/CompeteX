import { useState } from 'react'
import { ChevronDown, ChevronRight, Info } from 'lucide-react'

interface FxProvenanceDetailsProps {
  originalPrice?: string | null
  originalCurrency?: string | null
  convertedPrice?: string | null
  targetCurrency?: string | null
  exchangeRate?: string | null
  exchangeRateDate?: string | null
  exchangeRateTimestamp?: string | null
  fxSource?: string | null
  rateType?: string | null
  providerKey?: string | null
  freshness?: string | null
  unavailableReason?: string | null
  compactLabel?: string
}

export function FxProvenanceDetails({
  originalPrice,
  originalCurrency,
  convertedPrice,
  targetCurrency,
  exchangeRate,
  exchangeRateDate,
  exchangeRateTimestamp,
  fxSource,
  rateType,
  providerKey,
  freshness,
  unavailableReason,
  compactLabel,
}: FxProvenanceDetailsProps) {
  const [expanded, setExpanded] = useState(false)

  const hasFxInfo = Boolean(
    fxSource || exchangeRate || convertedPrice || unavailableReason || exchangeRateDate,
  )
  if (!hasFxInfo) {
    return null
  }

  const effectiveDate =
    exchangeRateDate || (exchangeRateTimestamp ? exchangeRateTimestamp.slice(0, 10) : null)

  const summaryText =
    compactLabel ||
    (fxSource ? `FX: ${fxSource}` : exchangeRate ? `FX Rate: ${exchangeRate}` : 'FX Details')

  const tooltipTitle = [
    fxSource ? `FX Data Source: ${fxSource}` : null,
    exchangeRate ? `Reference Exchange Rate: ${exchangeRate}` : null,
    effectiveDate ? `Exchange Rate Date: ${effectiveDate}` : null,
  ]
    .filter(Boolean)
    .join(' | ')

  return (
    <div className="mt-1 text-[11px]">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        title={tooltipTitle || 'View exchange rate provenance'}
        aria-expanded={expanded}
        className="inline-flex items-center gap-1 rounded border border-blue-500/30 bg-blue-950/30 px-1.5 py-0.5 text-[10px] font-medium text-blue-300 transition-colors hover:border-blue-400/50 hover:text-blue-200"
      >
        <Info className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>{summaryText}</span>
        {expanded ? (
          <ChevronDown className="h-3 w-3 shrink-0" aria-hidden="true" />
        ) : (
          <ChevronRight className="h-3 w-3 shrink-0" aria-hidden="true" />
        )}
      </button>

      {expanded && (
        <div
          role="region"
          aria-label="Exchange rate provenance"
          className="mt-1.5 space-y-1 rounded border border-slate-700/80 bg-[#0a111f] p-2 text-[11px] text-slate-300"
        >
          {originalPrice && originalCurrency && (
            <div className="flex items-center justify-between gap-3">
              <span className="text-slate-400">Original Price</span>
              <span className="font-mono text-slate-100 tabular-nums">
                {originalPrice} {originalCurrency}
              </span>
            </div>
          )}
          {targetCurrency && (
            <div className="flex items-center justify-between gap-3">
              <span className="text-slate-400">Converted Price</span>
              <span className="font-mono text-emerald-300 tabular-nums">
                {convertedPrice ? `${convertedPrice} ${targetCurrency}` : 'Unavailable'}
              </span>
            </div>
          )}
          {exchangeRate && (
            <div className="flex items-center justify-between gap-3">
              <span className="text-slate-400">Reference Exchange Rate</span>
              <span className="font-mono text-blue-200 tabular-nums">{exchangeRate}</span>
            </div>
          )}
          <div className="flex items-center justify-between gap-3">
            <span className="text-slate-400">Exchange Rate Date</span>
            <span className="font-mono text-slate-200 tabular-nums">{effectiveDate ?? '—'}</span>
          </div>
          <div className="flex items-center justify-between gap-3">
            <span className="text-slate-400">FX Data Source</span>
            <span className="text-right text-slate-200">
              {fxSource ?? 'Unavailable'}
              {rateType && rateType !== 'identity' ? ` · ${rateType}` : ''}
              {providerKey && providerKey !== 'blended' && providerKey !== 'identity'
                ? ` (${providerKey})`
                : ''}
            </span>
          </div>
          {freshness && (
            <div className="flex items-center justify-between gap-3">
              <span className="text-slate-400">Freshness</span>
              <span className="font-mono text-slate-300">{freshness}</span>
            </div>
          )}
          {unavailableReason && (
            <p className="pt-0.5 text-[10px] text-amber-300">{unavailableReason}</p>
          )}
        </div>
      )}
    </div>
  )
}
