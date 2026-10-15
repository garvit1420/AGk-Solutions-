import { createBrowserRouter, Navigate, RouterProvider } from 'react-router'

import { FullPageSpinner } from '@/components/FullPage'
import { AppShell } from '@/components/layout/AppShell'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { DashboardPage } from '@/features/dashboard/DashboardPage'

// Less-used screens load on first visit, keeping the initial download small.
const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    HydrateFallback: FullPageSpinner,
    children: [
      {
        element: <AppShell />,
        children: [
          { index: true, element: <DashboardPage /> },
          { path: 'fees', lazy: async () => ({ Component: (await import('@/features/fees/FeesPage')).FeesPage }) },
          { path: 'exams', lazy: async () => ({ Component: (await import('@/features/exams/ExamsPage')).ExamsPage }) },
          {
            path: 'exams/:examId',
            lazy: async () => ({ Component: (await import('@/features/exams/ExamSheetPage')).ExamSheetPage }),
          },
          {
            path: 'validation',
            lazy: async () => ({ Component: (await import('@/features/validation/ValidationPage')).ValidationPage }),
          },
          { path: 'results', lazy: async () => ({ Component: (await import('@/features/results/ResultsPage')).ResultsPage }) },
          {
            path: 'results/annual',
            lazy: async () => ({ Component: (await import('@/features/results/AnnualResultsPage')).AnnualResultsPage }),
          },
          {
            path: 'students',
            lazy: async () => ({ Component: (await import('@/features/students/StudentsPage')).StudentsPage }),
          },
        ],
      },
      // Printable pages render without the app's sidebar and header.
      {
        path: 'print/report-card/:resultId',
        lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).ReportCardPage }),
      },
      {
        path: 'print/annual-card/:resultId',
        lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).AnnualReportCardPage }),
      },
      { path: 'print/ptm', lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).PtmSheetPage }) },
      {
        path: 'print/admit-cards',
        lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).AdmitCardsPage }),
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
])

export function App() {
  return <RouterProvider router={router} />
}
