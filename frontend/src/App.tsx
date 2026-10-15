import { createBrowserRouter, Navigate, RouterProvider } from 'react-router'

import { AppShell } from '@/components/layout/AppShell'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { ExamSheetPage } from '@/features/exams/ExamSheetPage'
import { ExamsPage } from '@/features/exams/ExamsPage'
import { FeesPage } from '@/features/fees/FeesPage'
import { AdmitCardsPage, AnnualReportCardPage, PtmSheetPage, ReportCardPage } from '@/features/print/PrintPages'
import { AnnualResultsPage } from '@/features/results/AnnualResultsPage'
import { ResultsPage } from '@/features/results/ResultsPage'
import { StudentsPage } from '@/features/students/StudentsPage'
import { ValidationPage } from '@/features/validation/ValidationPage'

const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { index: true, element: <DashboardPage /> },
          { path: 'fees', element: <FeesPage /> },
          { path: 'exams', element: <ExamsPage /> },
          { path: 'exams/:examId', element: <ExamSheetPage /> },
          { path: 'validation', element: <ValidationPage /> },
          { path: 'results', element: <ResultsPage /> },
          { path: 'results/annual', element: <AnnualResultsPage /> },
          { path: 'students', element: <StudentsPage /> },
        ],
      },
      // Printable pages render without the app's header and navigation.
      { path: 'print/report-card/:resultId', element: <ReportCardPage /> },
      { path: 'print/annual-card/:resultId', element: <AnnualReportCardPage /> },
      { path: 'print/ptm', element: <PtmSheetPage /> },
      { path: 'print/admit-cards', element: <AdmitCardsPage /> },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
])

export function App() {
  return <RouterProvider router={router} />
}
