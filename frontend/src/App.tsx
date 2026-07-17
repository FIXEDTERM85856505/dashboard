import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppErrorBoundary } from './components/feedback/AppErrorBoundary'
import { AppShell } from './components/layout/AppShell'
import { AuthProvider } from './auth/AuthContext'
import { CalibrationDetailPage } from './pages/CalibrationDetailPage'
import { DashboardPage } from './pages/DashboardPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OidcCallbackPage } from './pages/OidcCallbackPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/auth/callback" element={<OidcCallbackPage />} />
      <Route element={<AuthProvider />}>
        <Route element={<AppShell />}>
          <Route path="/" element={<DashboardPage />} />
          <Route
            path="/positions/:positionId/talents/:talentId/calibration"
            element={<CalibrationDetailPage />}
          />
          <Route
            path="/positions/:positionId/talents/:talentId/talent-card"
            element={<CalibrationDetailPage mode="talent-card" />}
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  )
}

export function App() {
  return (
    <AppErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </QueryClientProvider>
    </AppErrorBoundary>
  )
}
