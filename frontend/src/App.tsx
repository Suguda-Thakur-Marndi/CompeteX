import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { ProtectedRoute } from '@/components/ProtectedRoute'
import { AuthProvider } from '@/hooks/AuthProvider'
import { AppLayout } from '@/layouts/AppLayout'
import { createQueryClient } from '@/lib/queryClient'
import { AnomalyCenterPage } from '@/pages/AnomalyCenterPage'
import { AiInsightsPage } from '@/pages/AiInsightsPage'
import { AlertCenterPage } from '@/pages/AlertCenterPage'
import {
  AutonomousResearchApprovalDetailPage,
  AutonomousResearchApprovalInboxPage,
  AutonomousResearchBuilderPage,
  AutonomousResearchDashboardPage,
  AutonomousResearchDetailPage,
  AutonomousResearchProjectDetailPage,
  AutonomousResearchProjectsPage,
} from '@/pages/AutonomousResearchPages'
import { ApprovalInboxModule } from '@/modules/autonomous_research/ApprovalInboxModule'
import { ExecutionMonitorPanel } from '@/modules/autonomous_research/ExecutionMonitorPanel'
import { ExecutionOverviewPlanTab } from '@/modules/autonomous_research/ExecutionWorkspaceShell'
import {
  EvidenceExplorerPanel,
  FindingsWorkspacePanel,
} from '@/modules/autonomous_research/FindingsEvidencePanel'
import { RecommendationsReportsPanel } from '@/modules/autonomous_research/RecommendationsReportsPanel'
import { ChangeIntelligencePage } from '@/pages/ChangeIntelligencePage'
import { CompetitorTrendsPage } from '@/pages/CompetitorTrendsPage'
import { CompetitorsPage } from '@/pages/CompetitorsPage'
import { ConnectorDetailPage } from '@/pages/ConnectorDetailPage'
import { ConnectorMarketplacePage } from '@/pages/ConnectorMarketplacePage'
import { DashboardPage } from '@/pages/DashboardPage'
import { DataCoveragePage } from '@/pages/DataCoveragePage'
import { DataSourcesPage } from '@/pages/DataSourcesPage'
import { DiscountTrendsPage } from '@/pages/DiscountTrendsPage'
import { ExecutiveReportDetailPage } from '@/pages/ExecutiveReportDetailPage'
import { ExecutiveReportsPage } from '@/pages/ExecutiveReportsPage'
import { ForecastingOverviewPage } from '@/pages/ForecastingOverviewPage'
import { GlobalMarketsPage } from '@/pages/GlobalMarketsPage'
import { LoginPage } from '@/pages/LoginPage'
import { MarketOpportunitiesPage } from '@/pages/MarketOpportunitiesPage'
import { ModelPerformancePage } from '@/pages/ModelPerformancePage'
import { MonitoringCenterPage } from '@/pages/MonitoringCenterPage'
import { MonitoringDetailPage } from '@/pages/MonitoringDetailPage'
import { NotificationSettingsPage } from '@/pages/NotificationSettingsPage'
import { PriceForecastingPage } from '@/pages/PriceForecastingPage'
import { PriceIntelligencePage } from '@/pages/PriceIntelligencePage'
import { ProductIntelligencePage } from '@/pages/ProductIntelligencePage'
import { ProductMatchingPage } from '@/pages/ProductMatchingPage'
import { RecommendationsPage } from '@/pages/RecommendationsPage'
import { RegisterPage } from '@/pages/RegisterPage'
import { ResearchHistoryPage } from '@/pages/ResearchHistoryPage'
import { ResearchWorkspacePage } from '@/pages/ResearchWorkspacePage'
import { ReviewIntelligencePage } from '@/pages/ReviewIntelligencePage'
import { SettingsPage } from '@/pages/SettingsPage'
import { SimulationsPage } from '@/pages/SimulationsPage'
import { StrategyCenterPage } from '@/pages/StrategyCenterPage'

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
          <Route path="/autonomous-research" element={<AutonomousResearchDashboardPage />} />
          <Route
            path="/autonomous-research/projects"
            element={<AutonomousResearchProjectsPage />}
          />
          <Route
            path="/autonomous-research/projects/:projectId"
            element={<AutonomousResearchProjectDetailPage />}
          />
          <Route path="/autonomous-research/new" element={<AutonomousResearchBuilderPage />} />
          <Route
            path="/autonomous-research/approvals"
            element={<AutonomousResearchApprovalInboxPage />}
          />
          <Route
            path="/autonomous-research/approvals/:approvalId"
            element={<AutonomousResearchApprovalDetailPage />}
          />
          <Route path="/autonomous-research/:id" element={<AutonomousResearchDetailPage />}>
            <Route index element={<ExecutionOverviewPlanTab />} />
            <Route path="execution" element={<ExecutionMonitorPanel />} />
            <Route path="findings" element={<FindingsWorkspacePanel />} />
            <Route path="recommendations" element={<RecommendationsReportsPanel />} />
            <Route path="evidence" element={<EvidenceExplorerPanel />} />
            <Route path="approvals" element={<ApprovalInboxModule />} />
          </Route>
          <Route path="/sources" element={<DataSourcesPage />} />
          <Route path="/connectors" element={<ConnectorMarketplacePage />} />
          <Route path="/connectors/:id" element={<ConnectorDetailPage />} />
          <Route path="/data-coverage" element={<DataCoveragePage />} />
          <Route path="/product-matching" element={<ProductMatchingPage />} />
          <Route path="/competitors" element={<CompetitorsPage />} />
          <Route path="/products" element={<ProductIntelligencePage />} />
          <Route path="/pricing" element={<PriceIntelligencePage />} />
          <Route path="/reviews" element={<ReviewIntelligencePage />} />
          <Route path="/opportunities" element={<MarketOpportunitiesPage />} />
          <Route path="/markets" element={<GlobalMarketsPage />} />
          <Route path="/insights" element={<AiInsightsPage />} />
          <Route path="/monitoring" element={<MonitoringCenterPage />} />
          <Route path="/monitoring/:id" element={<MonitoringDetailPage />} />
          <Route path="/changes" element={<ChangeIntelligencePage />} />
          <Route path="/alerts" element={<AlertCenterPage />} />
        <Route path="/strategy" element={<StrategyCenterPage />} />
        <Route path="/recommendations" element={<RecommendationsPage />} />
        <Route path="/reports" element={<ExecutiveReportsPage />} />
        <Route path="/reports/:id" element={<ExecutiveReportDetailPage />} />
          <Route path="/simulations" element={<SimulationsPage />} />
          <Route path="/forecasting" element={<ForecastingOverviewPage />} />
          <Route path="/forecasting/prices" element={<PriceForecastingPage />} />
          <Route path="/forecasting/competitors" element={<CompetitorTrendsPage />} />
          <Route path="/forecasting/discounts" element={<DiscountTrendsPage />} />
          <Route path="/forecasting/anomalies" element={<AnomalyCenterPage />} />
          <Route path="/forecasting/models" element={<ModelPerformancePage />} />
          <Route path="/history" element={<ResearchHistoryPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/settings/notifications" element={<NotificationSettingsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <ErrorBoundary scope="root">
      <QueryClientProvider client={defaultQueryClient}>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  )
}
