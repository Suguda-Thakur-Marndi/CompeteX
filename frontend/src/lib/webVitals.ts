export interface WebVitalMetric {
  name: 'TTFB' | 'FCP' | 'LCP' | 'CLS' | 'INP'
  value: number
  rating: 'good' | 'needs-improvement' | 'poor'
}

type VitalCallback = (metric: WebVitalMetric) => void

function rateMetric(name: WebVitalMetric['name'], value: number): WebVitalMetric['rating'] {
  const thresholds: Record<WebVitalMetric['name'], [number, number]> = {
    TTFB: [800, 1800],
    FCP: [1800, 3000],
    LCP: [2500, 4000],
    CLS: [0.1, 0.25],
    INP: [200, 500],
  }
  const [good, poor] = thresholds[name]
  if (value <= good) return 'good'
  if (value <= poor) return 'needs-improvement'
  return 'poor'
}

export function observeWebVitals(onMetric: VitalCallback): () => void {
  if (typeof window === 'undefined' || typeof PerformanceObserver === 'undefined') {
    return () => undefined
  }
  const observers: PerformanceObserver[] = []

  try {
    const navEntries = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[]
    if (navEntries.length > 0 && navEntries[0].responseStart > 0) {
      const ttfb = Math.round(navEntries[0].responseStart)
      onMetric({ name: 'TTFB', value: ttfb, rating: rateMetric('TTFB', ttfb) })
    }
  } catch {
    // Ignore unsupported navigation timing APIs
  }

  const register = (type: string, handler: (entries: PerformanceEntry[]) => void) => {
    try {
      const obs = new PerformanceObserver((list) => handler(list.getEntries()))
      obs.observe({ type, buffered: true })
      observers.push(obs)
    } catch {
      // Ignore unsupported observer types
    }
  }

  register('paint', (entries) => {
    const fcp = entries.find((e) => e.name === 'first-contentful-paint')
    if (fcp) {
      const val = Math.round(fcp.startTime)
      onMetric({ name: 'FCP', value: val, rating: rateMetric('FCP', val) })
    }
  })

  register('largest-contentful-paint', (entries) => {
    const last = entries[entries.length - 1]
    if (last) {
      const val = Math.round(last.startTime)
      onMetric({ name: 'LCP', value: val, rating: rateMetric('LCP', val) })
    }
  })

  let clsValue = 0
  register('layout-shift', (entries) => {
    for (const entry of entries) {
      const shift = entry as PerformanceEntry & { hadRecentInput?: boolean; value?: number }
      if (!shift.hadRecentInput && typeof shift.value === 'number') {
        clsValue += shift.value
      }
    }
    const rounded = Math.round(clsValue * 1000) / 1000
    onMetric({ name: 'CLS', value: rounded, rating: rateMetric('CLS', rounded) })
  })

  return () => {
    for (const obs of observers) {
      obs.disconnect()
    }
  }
}
