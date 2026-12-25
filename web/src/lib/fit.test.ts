import { describe, expect, test } from 'vitest'
import { blockerKind, matchRank, parseAnalysis, parseBlockers, parseCvState, parseFit, reasonsAgainst } from './fit'

// The texts as job_finder/storage.py writes them.
const FIT = '{"verdict": "strong", "met": 7, "total": 8, "missing": ["Cypress"], "blocker": ""}'

describe('what Python wrote', () => {
  test('a verdict with its counts', () => {
    expect(parseFit(FIT)).toEqual({ verdict: 'strong', met: 7, total: 8, missing: ['Cypress'], blocker: '' })
  })

  test('nothing, a broken text or an unknown verdict reads as not analysed', () => {
    for (const raw of [undefined, null, '', '{', '[]', '{"verdict": "great"}']) expect(parseFit(raw)).toBeNull()
  })

  test('blockers come as pairs of what and where', () => {
    expect(parseBlockers('[["wymagany niemiecki", "… German C1 …"], ["stawka do ok. 80 zł/h", ""]]')).toEqual([
      { what: 'wymagany niemiecki', phrase: '… German C1 …' },
      { what: 'stawka do ok. 80 zł/h', phrase: '' },
    ])
    for (const raw of ['', null, '{}', '[1, []]']) expect(parseBlockers(raw)).toEqual([])
  })

  test('the analysis keeps what the details show, and never invents a met requirement', () => {
    expect(parseAnalysis(JSON.stringify({
      requirements: [
        { text: 'API testing', core: true, covered: 'yes', facts: ['F1'] },
        { text: 'SQL', core: true, covered: 'partial', facts: ['F2'] },
        { text: 'Cypress', core: false, covered: 'maybe' },
        { core: true },
      ],
      nice: ['Jira'], same_as: 'QA Engineer — Acme', message: 'Hello', message_check: ['Selenium', 7, ''], cv_error: 'No Chrome. ',
    }))).toEqual({
      requirements: [
        { text: 'API testing', core: true, covered: 'yes' },
        { text: 'SQL', core: true, covered: 'partial' },
        { text: 'Cypress', core: false, covered: 'no' },
      ],
      nice: ['Jira'], sameAs: 'QA Engineer — Acme', message: 'Hello', messageCheck: ['Selenium'], cvError: 'No Chrome.',
    })
    // Analyses stored before the check existed.
    expect(parseAnalysis('{"message": "Hello"}')?.messageCheck).toEqual([])
    expect(parseAnalysis(null)).toBeNull()
  })

  test('CV states: only the three we know', () => {
    expect([parseCvState('requested'), parseCvState('ready'), parseCvState('failed')]).toEqual(['requested', 'ready', 'failed'])
    expect([parseCvState(''), parseCvState(null), parseCvState('later')]).toEqual([null, null, null])
  })
})

test('every label blockers.py uses has its kind', () => {
  expect(['wymagany niemiecki', 'dni w biurze', 'hybryda', 'kraj spoza Polski', 'stawka do ok. 80 zł/h', 'coś nowego'].map(blockerKind))
    .toEqual(['language', 'office', 'hybrid', 'country', 'rate', 'other'])
})

test('a reason both the analysis and the text give is listed once', () => {
  const blockers = [{ what: 'wymagany niemiecki', phrase: 'German C1' }]
  const fit = parseFit('{"verdict": "weak", "met": 0, "total": 0, "missing": [], "blocker": "wymagany niemiecki"}')
  expect(reasonsAgainst({ fit, blockers })).toEqual(blockers)
  expect(reasonsAgainst({ fit, blockers: [] })).toEqual([{ what: 'wymagany niemiecki', phrase: '' }])
})

test('best match: fitting first, not analysed in the middle, weak or blocked last', () => {
  const fit = (verdict: string) => parseFit(JSON.stringify({ verdict, met: 1, total: 2, missing: [], blocker: '' }))
  const ranks = [{ fit: fit('strong') }, { fit: fit('medium') }, {}, { fit: fit('weak') }, { fit: fit('strong'), blockers: [{ what: 'hybryda', phrase: '' }] }]
    .map(matchRank)
  expect(ranks).toEqual([...ranks].sort((a, b) => b - a))
  expect(new Set(ranks).size).toBe(ranks.length)
})
