import type { DocumentKind } from '../types'

export const KIND_COPY: Record<DocumentKind, { title: string; noun: string; examples: string[] }> = {
  id_card: { title: 'ID cards', noun: 'ID card', examples: ['Final Year ID Cards', 'First Year Student ID Cards', 'Staff ID Cards 2026'] },
  admit_card: {
    title: 'Admit cards',
    noun: 'admit card',
    examples: ['December Examination Admit Cards', 'Midterm Admit Cards', 'Practical Exam Admit Cards'],
  },
  result: { title: 'Results', noun: 'result', examples: ['B.Tech Semester 3 Results', 'Odd Semester Grade Cards', 'Midterm Marksheets'] },
  other: { title: 'Documents', noun: 'document', examples: ['Certificates', 'Hall Passes'] },
}
