/** The roll number in a file name such as "7.pdf" or "007.jpg", else "". */
export const rollFromName = (name: string) => {
  const stem = name.replace(/\.[^.]+$/, '')
  return /^\d+$/.test(stem) ? String(Number(stem)) : ''
}
