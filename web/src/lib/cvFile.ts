import type { OfferCv } from './types'

export interface NotesSection {
  heading: string
  items: string[]
}

// The notes beside a tailored CV (job_finder/tailor_cv.py _notes): "## Heading" and "- item"
// lines. The title and link above the first heading repeat the offer, so they are left out.
export function parseNotes(notes: string): NotesSection[] {
  const sections: NotesSection[] = []
  for (const line of notes.split('\n')) {
    if (line.startsWith('## ')) sections.push({ heading: line.slice(3).trim(), items: [] })
    else if (/^\s*- /.test(line)) sections.at(-1)?.items.push(line.replace(/^\s*- /, '').trim())
  }
  return sections.filter((section) => section.items.length > 0)
}

// Whether the notes list sentences written for this offer. The checks aren't airtight, so the owner
// reads those before the CV goes out.
export function hasNewSentences(notes: NotesSection[]): boolean {
  const written = notes.find(({ heading }) => heading.startsWith('Nowe zdania'))
  return written !== undefined && written.items[0] !== 'brak'
}

// On a phone the share sheet, whose "Save to Files" puts the PDF where application forms look
// for it; elsewhere a plain download. Must run straight from a tap, so the file is loaded first.
export async function savePdf({ fileName, pdf }: OfferCv): Promise<void> {
  const file = new File([pdf], fileName, { type: pdf.type })
  if (matchMedia('(pointer: coarse)').matches && navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file] })
      return
    } catch (error) {
      // Closed without choosing: nothing went wrong, and nothing more to do.
      if ((error as DOMException).name === 'AbortError') return
    }
  }
  const url = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  // The download reads the URL after the click returns.
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}
