import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { observeWebVitals, type WebVitalMetric } from '@/lib/webVitals'
import App from './App'
import './index.css'

const vitalsStore: WebVitalMetric[] = []
;(window as unknown as { __COMPETEX_VITALS__?: WebVitalMetric[] }).__COMPETEX_VITALS__ = vitalsStore
observeWebVitals((metric) => {
  vitalsStore.push(metric)
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
