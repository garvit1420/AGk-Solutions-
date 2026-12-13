import type { DocumentKind } from '../types'

export const KIND_COPY: Record<DocumentKind, { title: string; noun: string; examples: string[] }> = {
  id_card: { title: 'ID cards', noun: 'ID card', examples: ['CSE 7th Semester ID Cards', 'Class 10 Student ID Cards', 'Staff ID Cards 2026'] },
  admit_card: {
    title: 'Admit cards',
    noun: 'admit card',
    examples: ['December Examination Admit Cards', 'Half Yearly Admit Cards', 'Board Practical Admit Cards'],
  },
  result: { title: 'Results', noun: 'result', examples: ['Class 5 Annual Results', 'Term 1 Report Cards', 'Unit Test Marksheets'] },
  other: { title: 'Documents', noun: 'document', examples: ['Certificates', 'Hall Passes'] },
}
