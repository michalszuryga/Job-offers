import { expect, test } from 'vitest'
import { hasNewSentences, parseNotes } from './cvFile'

test('the notes come back as headings with their items, without the title and the link', () => {
  const notes = `# QA Engineer — Acme

https://board.test/acme

## Zmiany
- Profil zaczyna się od testów API

## Braki względem oferty
- brak

## Kontrola
- Słowa z oferty, które są w CV: 7 z 9. Nie ma: Cypress.
- Odrzucone zdania (w CV zostało zdanie z wersji podstawowej):
  - Acme: „Led a team” — nie ma w faktach
`
  expect(parseNotes(notes)).toEqual([
    { heading: 'Zmiany', items: ['Profil zaczyna się od testów API'] },
    { heading: 'Braki względem oferty', items: ['brak'] },
    {
      heading: 'Kontrola',
      items: [
        'Słowa z oferty, które są w CV: 7 z 9. Nie ma: Cypress.',
        'Odrzucone zdania (w CV zostało zdanie z wersji podstawowej):',
        'Acme: „Led a team” — nie ma w faktach',
      ],
    },
  ])
  expect(parseNotes('')).toEqual([])
})

test('sentences to read before sending are told from a CV that has none', () => {
  const notes = (items: string) => parseNotes(`## Nowe zdania, przeczytaj przed wysłaniem\n${items}\n\n## Zmiany\n- Profil\n`)
  expect(hasNewSentences(notes('- Profil: „Tests APIs.”\n- Acme: „Tested payments.”'))).toBe(true)
  expect(hasNewSentences(notes('- brak'))).toBe(false)
  expect(hasNewSentences(parseNotes('## Zmiany\n- Profil\n'))).toBe(false)
})
