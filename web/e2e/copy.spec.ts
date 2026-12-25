import { expect, test, type Page } from '@playwright/test'
import { closeFilters, openFilters, viewTab } from './filters'
import { analysed, mockSupabase, offer, signIn } from './supabase-mock'

// Plan §1 #1: nothing raw on screen — no enums, snake_case keys, nulls or raw errors.
const RAW = /TO_REVIEW|READY_TO_APPLY|CV_GENERATED|_penalty|matched_|salary_assessment|cv_state|same_as|\b(?:strong|medium|weak)\b|\[object|Invalid Date|\bnull\b|undefined|NaN/
// English UI words that must not survive in the Polish UI. Scraped text (titles, "Remote") stays as written.
const ENGLISH = /\b(?:ago|Last fetch|offers?|published|month|Loading|Score|Saved?|Total|Matched|failed|Role|Freshness|points|requirements|ready|queue|answered|quiet|Reviewed|Applied|Interview|Rejected|Good fit|Met|Partly|Missing|must-have|Needs|Rate|Make|Message)\b/

const daysAgo = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString()

// One of each thing the redesigned views put into words. Labels under `blockers` are stored in
// Polish, whatever the page's language.
const ANALYSED = 'QA Engineer (API)'
const AGAINST = 'QA Specialist'
const MIXED = [
  offer('ready', ANALYSED, 'Northwind', 70, 5, {
    cv_state: 'ready',
    ...analysed('strong', [
      ['Postman', 'yes', true], ['SQL', 'yes', true], ['Playwright', 'yes'], ['Jira', 'yes'],
      ['Testy kontraktowe', 'partial'], ['JMeter', 'no', true],
    ], { nice: ['healthcare'], same_as: 'QA Analyst — Tundra', message: 'Dzień dobry, testuję API w Postmanie.' }),
  }),
  offer('against', AGAINST, 'Kite', 60, 8, {
    blockers: JSON.stringify([['wymagany niemiecki', 'Niemiecki C1'], ['stawka do ok. 95 zł/h', '']]),
  }),
  offer('queued', 'Test Analyst', 'Osprey', 61, 30, { application_status: 'REVIEW', cv_state: 'requested' }),
  offer('interview', 'API Tester', 'Cedar', 58, 300, { application_status: 'INTERVIEW', applied_at: daysAgo(12) }),
  offer('rejected', 'Quality Engineer', 'Birch', 52, 500, { application_status: 'REJECTED', applied_at: daysAgo(20) }),
  offer('quiet', 'Tester API', 'Maple', 50, 260, { application_status: 'APPLIED', applied_at: daysAgo(9) }),
  offer('waiting', 'Tester SQL', 'Elm', 49, 90, { application_status: 'APPLIED', applied_at: daysAgo(2) }),
]
const MIXED_NEW = MIXED.slice(0, 2).map((row) => row.external_id)

const bodyText = (page: Page) => page.evaluate(() => document.body.innerText)

async function openDetails(page: Page, title: string) {
  await page.locator('.offer', { hasText: title }).click()
  return page.getByRole('complementary')
}

test('list and details show labels, never raw values', async ({ page }) => {
  await mockSupabase(page)
  await signIn(page)
  await page.goto('./')

  await viewTab(page, 'All').check()
  await expect(page.locator('.offer')).toHaveCount(4)
  await expect(page.locator('.offer', { hasText: 'Senior QA Engineer' })).toContainText('75 points')
  const details = await openDetails(page, 'Senior QA Engineer')
  await expect(details.getByText('Full description of Senior QA Engineer.')).toBeVisible()

  const breakdown = details.getByRole('list', { name: 'Score breakdown' })
  for (const label of ['Role', 'Technologies', 'Remote', 'Contract', 'Freshness']) {
    await expect(breakdown).toContainText(label)
  }
  await expect(breakdown).toContainText('+20 / 20')
  await expect(details.getByRole('heading', { name: 'Score 75 / 100' })).toBeVisible()
  await expect(details.getByText('Total 75 / 100')).toBeVisible()

  // The collapsed description comes back as a heading and bullet lists, as text.
  await expect(details.getByRole('heading', { name: 'Wymagania' })).toBeVisible()
  await expect(details.getByRole('listitem').filter({ hasText: 'Playwright i TypeScript' })).toBeVisible()

  expect(await bodyText(page)).not.toMatch(RAW)
})

test('an offer without a publication date says so in a whole sentence', async ({ page }) => {
  await mockSupabase(page)
  await signIn(page)
  await page.goto('./')

  // Undated offers are in no batch, so only the All view has it.
  await viewTab(page, 'All').check()
  const details = await openDetails(page, 'QA Automation Engineer')
  await expect(details.getByText('Publication date unknown')).toBeVisible()
  await expect(details).not.toContainText('published date unknown')
  // Its own breakdown: the title penalty, and no salary bonus without a salary.
  await expect(details.getByRole('list', { name: 'Score breakdown' })).toContainText('"Automation" in title')
  await expect(details.getByText('Total 30 / 100')).toBeVisible()
})

test("an analysed offer and the reasons against one are told in the page's words", async ({ page }) => {
  await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
  await signIn(page)
  await page.goto('./')

  // "4/6" for the eye, the whole sentence for a screen reader.
  const row = page.locator('.offer', { hasText: ANALYSED })
  await expect(row.getByText('4/6', { exact: true })).toBeVisible()
  await expect(row).toHaveAccessibleName(/You meet 4 of 6 requirements/)
  await expect(row).toContainText('CV ready')
  // The kinds of reason are translated, not shown as the database has them.
  const against = page.locator('.offer', { hasText: AGAINST })
  await expect(against).toContainText('Needs another language · Rate below your minimum')
  await expect(against).not.toContainText(/wymagany|stawka/)

  const details = await openDetails(page, ANALYSED)
  await expect(details.getByRole('heading', { name: /^You meet 4 of 6 requirements/ })).toContainText('Good fit')
  // What is missing comes first, and each line says how it stands, not only with an icon.
  const requirement = (text: string) => details.getByRole('listitem').filter({ hasText: text })
  await expect(requirement('JMeter')).toHaveText('Missing: JMeter · must-have')
  await expect(requirement('Testy kontraktowe')).toHaveText('Partly met: Testy kontraktowe')
  await expect(requirement('Postman')).toHaveText('Met: Postman')
  await expect(details.getByText('Nice to have for this offer: healthcare')).toBeVisible()
  await expect(details.getByText('Looks like one you already applied to: QA Analyst — Tundra')).toBeVisible()
  await expect(details.getByRole('button', { name: 'Save the PDF' })).toBeVisible()
  await expect(details.getByRole('heading', { name: 'Message to the recruiter' })).toBeVisible()
  // The points step back once the requirements are known.
  await expect(details.getByText('Score 70 / 100')).toBeVisible()
  await expect(details.getByRole('list', { name: 'Score breakdown' })).toBeHidden()
  expect(await bodyText(page)).not.toMatch(RAW)
})

test('the status line says what each view holds, and how much of it filters leave', async ({ page }) => {
  await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
  await signIn(page)
  await page.goto('./')

  const line = page.locator('.batch__summary')
  const failedSource = page.getByRole('button', { name: 'Pracuj.pl failed' })
  await expect(viewTab(page, 'New')).toBeChecked()
  await expect(line).toHaveText('2 new · fetched 2 h ago')
  await expect(failedSource).toBeVisible()

  // The last fetch has no part in the CVs and the applications, so neither has its failure.
  await viewTab(page, 'CVs').check()
  await expect(line).toHaveText('1 ready · 1 in the queue')
  await expect(failedSource).toHaveCount(0)
  await viewTab(page, 'Applied').check()
  await expect(line).toHaveText('2 answered · 1 quiet for over a week')
  await expect(failedSource).toHaveCount(0)
  await viewTab(page, 'All').check()
  await expect(line).toHaveText('7 of 7 offers')
  await expect(failedSource).toBeVisible()

  await viewTab(page, 'New').check()
  await openFilters(page)
  await page.getByRole('radio', { name: '65+' }).check()
  await closeFilters(page)
  await expect(line).toHaveText('1 of 2 offers')
})

test('the status filter offers grouped labels, keeping enum values', async ({ page }) => {
  await mockSupabase(page)
  await signIn(page)
  await page.goto('./')

  // Only the All view filters by status.
  await viewTab(page, 'All').check()
  await openFilters(page)
  const status = page.getByLabel('Status')
  await expect(status.locator('optgroup')).toHaveCount(4)
  const groups = await status.locator('optgroup').evaluateAll((els) => els.map((el) => el.getAttribute('label')))
  expect(groups).toEqual(['Triage', 'Preparing', 'Active', 'Closed'])
  await status.selectOption({ label: 'Ready to apply' })
  await expect(status).toHaveValue('READY_TO_APPLY')
  await expect(page.locator('.offer')).toHaveCount(0)
})

test('a load error is friendly, keeps the raw text folded, and recovers', async ({ page }) => {
  await mockSupabase(page, { failJobs: 1 })
  await signIn(page)
  await page.goto('./')

  await expect(page.getByRole('alert')).toHaveText("Couldn't load offers. Check your connection.")
  const technical = page.locator('details', { hasText: 'Technical details' })
  await expect(technical).not.toHaveAttribute('open')
  // innerText leaves out the closed <details>, so the Supabase message is nowhere on screen.
  expect(await bodyText(page)).not.toContain('statement timeout')

  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.offer').first()).toBeVisible()
})

test('says when the list stops at its row limit', async ({ page }) => {
  await mockSupabase(page, { total: 2400 })
  await signIn(page)
  await page.goto('./')

  await expect(page.getByText('Showing the first 4 offers')).toBeVisible()
})

test.describe('in Polish', () => {
  test.use({ locale: 'pl-PL' })

  test('follows the browser language, statuses included', async ({ page }) => {
    const supabase = await mockSupabase(page)
    await signIn(page)
    await page.goto('./')

    await expect(page.locator('html')).toHaveAttribute('lang', 'pl')
    await expect(page.locator('.batch__summary')).toHaveText('2 nowe · pobrano 2 godz. temu')
    await expect(page.locator('.offer').first()).toContainText('≈ 119–149 PLN/h')
    await expect(page.locator('.offer').first()).toContainText('20 000–25 000 PLN/mies.')

    const details = await openDetails(page, 'Senior QA Engineer')
    await expect(details.getByRole('list', { name: 'Składowe wyniku' })).toContainText('Stanowisko')
    // The status saves as soon as it is picked (P7); Save is for the rate and notice.
    await details.getByLabel('Status').selectOption({ label: 'Wysłano' })
    await details.getByLabel('Zaproponowana stawka').fill('140 PLN/godz. B2B')
    await details.getByRole('button', { name: 'Zapisz' }).click()
    await expect(details.getByRole('status')).toHaveText('Zapisano.')
    // Opening it marked it Reviewed first (P6).
    expect(supabase.rpcCalls).toMatchObject([
      { p_status: 'REVIEW' }, { p_status: 'APPLIED' }, { p_status: 'APPLIED', p_rate: '140 PLN/godz. B2B' },
    ])

    const back = details.getByRole('button', { name: 'Wróć do listy' })
    if (await back.isVisible()) await back.click()
    await expect(page.locator('.offer', { hasText: 'Senior QA Engineer' }).locator('.ui-status-pill')).toHaveText('Wysłano')
    const text = await bodyText(page)
    expect(text).not.toMatch(RAW)
    expect(text).not.toMatch(ENGLISH)
  })

  test('every view, an analysed offer and the reasons against one leave no English behind', async ({ page }) => {
    await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
    await signIn(page)
    await page.goto('./')

    for (const [name, line] of [
      ['Nowe', '2 nowe · pobrano 2 godz. temu'],
      ['CV', '1 gotowe · 1 w kolejce'],
      ['Wysłane', '2 z odpowiedzią · 1 bez odpowiedzi ponad tydzień'],
      ['Wszystkie', '7 z 7 ofert'],
    ]) {
      await page.getByRole('group', { name: 'Widok' }).getByRole('radio', { name: new RegExp(`^${name}`) }).check()
      await expect(page.locator('.batch__summary')).toHaveText(line)
      const text = await bodyText(page)
      expect(text, name).not.toMatch(RAW)
      expect(text, name).not.toMatch(ENGLISH)
    }

    for (const [title, words] of [
      [ANALYSED, ['Spełniasz 4 z 6 wymagań', 'Pasujesz', 'Brakuje: JMeter · kluczowe', 'Zapisz PDF', 'Wiadomość do rekrutera']],
      // Polish is what the database holds, so here the reason keeps its own wording.
      [AGAINST, ['Sprawdź przed wysłaniem', 'wymagany niemiecki', 'Niemiecki C1', 'Zrób CV']],
      ['API Tester', ['Jest odpowiedź?', 'Rozmowa', 'Odmowa', 'Wysłane 12 dni temu']],
    ] as const) {
      const details = await openDetails(page, title)
      await expect(details.getByText(`Full description of ${title}.`)).toBeVisible()
      for (const word of words) await expect(details).toContainText(word)
      const text = await bodyText(page)
      expect(text, title).not.toMatch(RAW)
      expect(text, title).not.toMatch(ENGLISH)
      await page.keyboard.press('Escape')
      await expect(details).toBeHidden()
    }
  })
})
