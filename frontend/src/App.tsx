import { lazy, Suspense } from 'react'
import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { ProtectedRoute } from '@/components/ProtectedRoute'
import { LoadingState } from '@/components/StatePanels'
import { AuthProvider } from '@/hooks/AuthProvider'
import { AppLayout } from '@/layouts/AppLayout'
import { createQueryClient } from '@/lib/queryClient'

// Route-level code splitting via React.lazy + Suspense (Phase 12 Stage 6)
const LoginPage = lazy(() => import('@/pages/LoginPage').then((m) => ({ default: m.LoginPage })))
const RegisterPage = lazy(() => import('@/pages/RegisterPage').then((m) => ({ default: m.RegisterPage })))
const DashboardPage = lazy(() => import('@/pages/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const ResearchWorkspacePage = lazy(() => import('@/pages/ResearchWorkspacePage').then((m) => ({ default: m.ResearchWorkspacePage })))
const AutonomousResearchDashboardPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchDashboardPage })))
const AutonomousResearchProjectsPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchProjectsPage })))
const AutonomousResearchProjectDetailPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchProjectDetailPage })))
const AutonomousResearchBuilderPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchBuilderPage })))
const AutonomousResearchDetailPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchDetailPage })))
const AutonomousResearchApprovalInboxPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchApprovalInboxPage })))
const AutonomousResearchApprovalDetailPage = lazy(() => import('@/pages/AutonomousResearchPages').then((m) => ({ default: m.AutonomousResearchApprovalDetailPage })))
const ApprovalInboxModule = lazy(() => import('@/modules/autonomous_research/ApprovalInboxModule').then((m) => ({ default: m.ApprovalInboxModule })))
const ExecutionMonitorPanel = lazy(() => import('@/modules/autonomous_research/ExecutionMonitorPanel').then((m) => ({ default: m.ExecutionMonitorPanel })))
const ExecutionOverviewPlanTab = lazy(() => import('@/modules/autonomous_research/ExecutionWorkspaceShell').then((m) => ({ default: m.ExecutionOverviewPlanTab })))
const FindingsWorkspacePanel = lazy(() => import('@/modules/autonomous_research/FindingsEvidencePanel').then((m) => ({ default: m.FindingsWorkspacePanel })))
const EvidenceExplorerPanel = lazy(() => import('@/modules/autonomous_research/FindingsEvidencePanel').then((m) => ({ default: m.EvidenceExplorerPanel })))
const RecommendationsReportsPanel = lazy(() => import('@/modules/autonomous_research/RecommendationsReportsPanel').then((m) => ({ default: m.RecommendationsReportsPanel })))
const DataSourcesPage = lazy(() => import('@/pages/DataSourcesPage').then((m) => ({ default: m.DataSourcesPage })))
const ConnectorMarketplacePage = lazy(() => import('@/pages/ConnectorMarketplacePage').then((m) => ({ default: m.ConnectorMarketplacePage })))
const ConnectorDetailPage = lazy(() => import('@/pages/ConnectorDetailPage').then((m) => ({ default: m.ConnectorDetailPage })))
const DataCoveragePage = lazy(() => import('@/pages/DataCoveragePage').then((m) => ({ default: m.DataCoveragePage })))
const ProductMatchingPage = lazy(() => import('@/pages/ProductMatchingPage').then((m) => ({ default: m.ProductMatchingPage })))
const CompetitorsPage = lazy(() => import('@/pages/CompetitorsPage').then((m) => ({ default: m.CompetitorsPage })))
const ProductIntelligencePage = lazy(() => import('@/pages/ProductIntelligencePage').then((m) => ({ default: m.ProductIntelligencePage })))
const PriceIntelligencePage = lazy(() => import('@/pages/PriceIntelligencePage').then((m) => ({ default: m.PriceIntelligencePage })))
const ReviewIntelligencePage = lazy(() => import('@/pages/ReviewIntelligencePage').then((m) => ({ default: m.ReviewIntelligencePage })))
const MarketOpportunitiesPage = lazy(() => import('@/pages/MarketOpportunitiesPage').then((m) => ({ default: m.MarketOpportunitiesPage })))
const GlobalMarketsPage = lazy(() => import('@/pages/GlobalMarketsPage').then((m) => ({ default: m.GlobalMarketsPage })))
const AiInsightsPage = lazy(() => import('@/pages/AiInsightsPage').then((m) => ({ default: m.AiInsightsPage })))
const MonitoringCenterPage = lazy(() => import('@/pages/MonitoringCenterPage').then((m) => ({ default: m.MonitoringCenterPage })))
const MonitoringDetailPage = lazy(() => import('@/pages/MonitoringDetailPage').then((m) => ({ default: m.MonitoringDetailPage })))
const ChangeIntelligencePage = lazy(() => import('@/pages/ChangeIntelligencePage').then((m) => ({ default: m.ChangeIntelligencePage })))
const AlertCenterPage = lazy(() => import('@/pages/AlertCenterPage').then((m) => ({ default: m.AlertCenterPage })))
const StrategyCenterPage = lazy(() => import('@/pages/StrategyCenterPage').then((m) => ({ default: m.StrategyCenterPage })))
const RecommendationsPage = lazy(() => import('@/pages/RecommendationsPage').then((m) => ({ default: m.RecommendationsPage })))
const ExecutiveReportsPage = lazy(() => import('@/pages/ExecutiveReportsPage').then((m) => ({ default: m.ExecutiveReportsPage })))
const ExecutiveReportDetailPage = lazy(() => import('@/pages/ExecutiveReportDetailPage').then((m) => ({ default: m.ExecutiveReportDetailPage })))
const SimulationsPage = lazy(() => import('@/pages/SimulationsPage').then((m) => ({ default: m.SimulationsPage })))
const ForecastingOverviewPage = lazy(() => import('@/pages/ForecastingOverviewPage').then((m) => ({ default: m.ForecastingOverviewPage })))
const PriceForecastingPage = lazy(() => import('@/pages/PriceForecastingPage').then((m) => ({ default: m.PriceForecastingPage })))
const CompetitorTrendsPage = lazy(() => import('@/pages/CompetitorTrendsPage').then((m) => ({ default: m.CompetitorTrendsPage })))
const DiscountTrendsPage = lazy(() => import('@/pages/DiscountTrendsPage').then((m) => ({ default: m.DiscountTrendsPage })))
const AnomalyCenterPage = lazy(() => import('@/pages/AnomalyCenterPage').then((m) => ({ default: m.AnomalyCenterPage })))
const ModelPerformancePage = lazy(() => import('@/pages/ModelPerformancePage').then((m) => ({ default: m.ModelPerformancePage })))
const ResearchHistoryPage = lazy(() => import('@/pages/ResearchHistoryPage').then((m) => ({ default: m.ResearchHistoryPage })))
const SettingsPage = lazy(() => import('@/pages/SettingsPage').then((m) => ({ default: m.SettingsPage })))
const NotificationSettingsPage = lazy(() => import('@/pages/NotificationSettingsPage').then((m) => ({ default: m.NotificationSettingsPage })))

const defaultQueryClient = createQueryClient()

export function AppRoutes() {
  return (
    <Suspense fallback={<LoadingState label="Loading workspace module..." />}>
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
    </Suspense>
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
