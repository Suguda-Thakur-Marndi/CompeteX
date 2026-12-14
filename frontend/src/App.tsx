import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute } from '@/components/ProtectedRoute'
import { AuthProvider } from '@/hooks/AuthProvider'
import { AppLayout } from '@/layouts/AppLayout'
import { createQueryClient } from '@/lib/queryClient'
import { AiInsightsPage } from '@/pages/AiInsightsPage'
import { CompetitorsPage } from '@/pages/CompetitorsPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { DataSourcesPage } from '@/pages/DataSourcesPage'
import { GlobalMarketsPage } from '@/pages/GlobalMarketsPage'
import { LoginPage } from '@/pages/LoginPage'
import { PriceIntelligencePage } from '@/pages/PriceIntelligencePage'
import { ProductIntelligencePage } from '@/pages/ProductIntelligencePage'
import { RegisterPage } from '@/pages/RegisterPage'
import { ResearchHistoryPage } from '@/pages/ResearchHistoryPage'
import { ResearchWorkspacePage } from '@/pages/ResearchWorkspacePage'
import { ReviewIntelligencePage } from '@/pages/ReviewIntelligencePage'
import { SettingsPage } from '@/pages/SettingsPage'

const defaultQueryClient = createQueryClient()

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/research" element={<ResearchWorkspacePage />} />
          <Route path="/sources" element={<DataSourcesPage />} />
          <Route path="/competitors" element={<CompetitorsPage />} />
          <Route path="/products" element={<ProductIntelligencePage />} />
          <Route path="/pricing" element={<PriceIntelligencePage />} />
          <Route path="/reviews" element={<ReviewIntelligencePage />} />
          <Route path="/markets" element={<GlobalMarketsPage />} />
          <Route path="/insights" element={<AiInsightsPage />} />
          <Route path="/history" element={<ResearchHistoryPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={defaultQueryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}
