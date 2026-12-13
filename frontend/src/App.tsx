import { createBrowserRouter, Navigate, RouterProvider } from 'react-router'

import { FullPageSpinner } from '@/components/FullPage'
import { AppShell } from '@/components/layout/AppShell'
import { LoginPage } from '@/features/auth/LoginPage'
import { ChangePasswordPage } from '@/features/auth/ChangePasswordPage'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { ConfigureOnly, ParentOnly, StaffOnly, StudentOnly, TeacherOnly } from '@/features/auth/RoleGate'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { ParentShell } from '@/features/parent/ParentShell'
import { SetupShell } from '@/features/setup/SetupShell'
import { StudentShell } from '@/features/student/StudentShell'
import { TeacherShell } from '@/features/teacher/TeacherShell'

// Less-used screens load on first visit, keeping the initial download small.
const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    HydrateFallback: FullPageSpinner,
    children: [
      // Reached by anyone signed in; forced on a parent with a temporary password.
      { path: 'change-password', element: <ChangePasswordPage /> },
      // Marksheets: staff open any, a parent only their own child's (the server enforces it).
      {
        path: 'print/report-card/:resultId',
        lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).ReportCardPage }),
      },
      {
        path: 'print/annual-card/:resultId',
        lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).AnnualReportCardPage }),
      },
      // The college areas for students and teachers.
      {
        element: <StudentOnly />,
        children: [
          {
            path: 'student',
            element: <StudentShell />,
            children: [
              {
                index: true,
                lazy: async () => ({ Component: (await import('@/features/student/MyResultsPage')).MyResultsPage }),
              },
              {
                path: 'subjects/:subjectId',
                lazy: async () => ({ Component: (await import('@/features/student/SubjectDetailPage')).SubjectDetailPage }),
              },
              {
                path: 'fees',
                lazy: async () => ({ Component: (await import('@/features/student/FeesPage')).FeesPage }),
              },
              {
                path: 'queries',
                lazy: async () => ({ Component: (await import('@/features/student/QueriesPage')).QueriesPage }),
              },
              {
                path: 'feedback',
                lazy: async () => ({ Component: (await import('@/features/student/FeedbackPage')).FeedbackPage }),
              },
              {
                path: 'profile',
                lazy: async () => ({ Component: (await import('@/features/student/ProfilePage')).ProfilePage }),
              },
            ],
          },
        ],
      },
      {
        element: <TeacherOnly />,
        children: [
          {
            path: 'teacher',
            element: <TeacherShell />,
            children: [
              {
                index: true,
                lazy: async () => ({ Component: (await import('@/features/teacher/PapersPage')).PapersPage }),
              },
              {
                path: 'papers/:paperId',
                lazy: async () => ({ Component: (await import('@/features/teacher/PaperPage')).PaperPage }),
              },
              {
                path: 'results',
                lazy: async () => ({ Component: (await import('@/features/teacher/ResultsPage')).TeacherResultsPage }),
              },
              {
                path: 'queries',
                lazy: async () => ({ Component: (await import('@/features/teacher/QueryInboxPage')).QueryInboxPage }),
              },
              {
                path: 'queries/:queryId',
                lazy: async () => ({ Component: (await import('@/features/teacher/QueryReviewPage')).QueryReviewPage }),
              },
              {
                path: 'photos',
                lazy: async () => ({ Component: (await import('@/features/teacher/PhotosPage')).PhotosPage }),
              },
            ],
          },
        ],
      },
      // Parents get their own portal. Everything below is staff-only.
      {
        element: <ParentOnly />,
        children: [
          {
            element: <ParentShell />,
            children: [
              ...['parent', 'parent/report-cards', 'parent/fees', 'parent/receipts'].map((path) => ({
                path,
                lazy: async () => ({
                  Component: (await import('@/features/parent/ParentHomePage')).ParentHomePage,
                }),
              })),
            ],
          },
        ],
      },
      {
        element: <StaffOnly />,
        children: [
      // School setup sits outside the staff shell: a new school has no exam
      // terms yet and the shell cannot open without them.
      {
        element: <ConfigureOnly />,
        children: [
          {
            element: <SetupShell />,
            children: [
              {
                path: 'setup',
                lazy: async () => ({ Component: (await import('@/features/setup/SetupPage')).SetupPage }),
              },
            ],
          },
        ],
      },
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
            path: 'my-class',
            lazy: async () => ({ Component: (await import('@/features/class/MyClassPage')).MyClassPage }),
          },
          {
            path: 'my-classes',
            lazy: async () => ({ Component: (await import('@/features/teaching/MyClassesPage')).MyClassesPage }),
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
          {
            path: 'documents',
            lazy: async () => ({ Component: (await import('@/features/documents/home/DocumentsPage')).DocumentsPage }),
          },
        ],
      },
      // The document studio is a full-screen editor with its own header.
      {
        path: 'studio/:projectId/print',
        lazy: async () => ({ Component: (await import('@/features/documents/drafts/PrintPage')).StudioPrintPage }),
      },
      {
        path: 'studio/:projectId/*',
        lazy: async () => ({ Component: (await import('@/features/documents/studio/StudioPage')).StudioPage }),
      },
      // Printable pages render without the app's sidebar and header.
      { path: 'print/ptm', lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).PtmSheetPage }) },
      {
        path: 'print/admit-cards',
        lazy: async () => ({ Component: (await import('@/features/print/PrintPages')).AdmitCardsPage }),
      },
        ],
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
])

export function App() {
  return <RouterProvider router={router} />
}
