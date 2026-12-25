import { expect, test, type Page } from '@playwright/test'
import { closeFilters, filtersSheet, openFilters, statusLine, viewTab } from './filters'
import { mockSupabase, NEW_IDS, offer, OFFERS, signIn } from './supabase-mock'

// What each view holds, the list's states (plan §4.10) and the New view's edges (§4.5), on a fixed clock (§6):
// 10:00 in Warsaw, so the next full fetch is "today around 11:00" and every age is the same each run.
const FIXED_NOW = Date.parse('2026-10-08T10:00:00+02:00')

// Desktop repeats some of the list's words in Next steps beside it.
const list = (page: Page) => page.locator('.offers-pane')

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(FIXED_NOW)
  await signIn(page)
})

// Offers for every view: two new (one opened before), CVs asked for and made, applications with
// and without an answer.
const daysAgo = (days: number) => new Date(FIXED_NOW - days * 86_400_000).toISOString()
const EVERYWHERE = [
  // Its CV is no longer waiting for anything: the application is out.
  offer('quiet', 'Quality Engineer', 'Quiet', 80, 200, { application_status: 'APPLIED', applied_at: daysAgo(9), cv_state: 'ready' }),
  offer('fresh', 'API Tester', 'Fresh', 70, 2),
  offer('talks', 'Software Tester', 'Talks', 66, 100, { application_status: 'INTERVIEW', applied_at: daysAgo(12) }),
  offer('asked', 'Test Analyst', 'Asked', 60, 5, { application_status: 'REVIEW', cv_state: 'requested', source: 'No Fluff Jobs' }),
  offer('made', 'QA Engineer', 'Made', 55, 30, { application_status: 'REVIEW', cv_state: 'ready' }),
  offer('declined', 'QA Lead', 'Declined', 50, 300, { application_status: 'REJECTED', applied_at: daysAgo(20) }),
]
const EVERYWHERE_NEW = ['https://board.test/fresh', 'https://board.test/asked']
const VIEWS = [
  { view: 'New', tab: 'New 1', line: '2 new · fetched 2 h ago', titles: ['API Tester', 'Test Analyst'], fetch: true },
  { view: 'CVs', tab: 'CVs 1', line: '1 ready · 1 in the queue', titles: ['QA Engineer', 'Test Analyst'], fetch: false },
  // By the day they were sent, newest first.
  { view: 'Applied', tab: 'Applied', line: '2 answered · 1 quiet for over a week', titles: ['Quality Engineer', 'Software Tester', 'QA Lead'], fetch: false },
  {
    view: 'All', tab: 'All', line: '6 of 6 offers', fetch: true,
    titles: ['Quality Engineer', 'API Tester', 'Software Tester', 'Test Analyst', 'QA Engineer', 'QA Lead'],
  },
] as const

test('each view lists its own offers and says what it holds', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, offers: EVERYWHERE, newIds: EVERYWHERE_NEW })
  await page.goto('./')

  await expect(page.getByRole('group', { name: 'View' }).getByRole('radio')).toHaveCount(4)
  await expect(viewTab(page, 'New')).toBeChecked()
  for (const { view, tab, line, titles, fetch } of VIEWS) {
    await viewTab(page, view).check()
    await expect(page.getByRole('radio', { name: tab, exact: true })).toBeChecked()
    await expect(page.locator('.offer-title')).toHaveText([...titles])
    await expect(statusLine(page)).toHaveText(line)
    // How the fetch went matters only where its offers are.
    await expect(page.getByRole('button', { name: 'Pracuj.pl failed' })).toHaveCount(fetch ? 1 : 0)
  }
})

test('narrowed by a filter, every view says how much of it shows', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, offers: EVERYWHERE, newIds: EVERYWHERE_NEW })
  await page.goto('./')
  await openFilters(page)
  await filtersSheet(page).getByLabel('Source').selectOption('No Fluff Jobs')
  await closeFilters(page)

  for (const [view, line] of [['New', '1 of 2 offers'], ['CVs', '1 of 2 offers'], ['Applied', '0 of 3 offers'], ['All', '1 of 6 offers']] as const) {
    await viewTab(page, view).check()
    await expect(statusLine(page)).toHaveText(line)
  }
  // Clearing them brings the whole view back.
  await page.getByRole('button', { name: 'Clear all' }).click()
  await expect(statusLine(page)).toHaveText('6 of 6 offers')
})

test('the Filters sheet holds the filters of the current view only', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, offers: EVERYWHERE, newIds: EVERYWHERE_NEW })
  await page.goto('./')
  const sheet = filtersSheet(page)
  const every = ['Published', 'Min score', 'Status', 'Source', 'Work mode', 'Sort'] as const
  for (const [view, shown] of [
    ['New', ['Min score', 'Source', 'Work mode', 'Sort']],
    ['CVs', ['Source']],
    ['Applied', ['Source']],
    ['All', every],
  ] as const) {
    await viewTab(page, view).check()
    await openFilters(page)
    for (const name of every) {
      const control = sheet.getByRole('group', { name, exact: true }).or(sheet.getByRole('combobox', { name, exact: true }))
      await expect(control, `${name} in ${view}`).toHaveCount((shown as readonly string[]).includes(name) ? 1 : 0)
    }
    await closeFilters(page)
  }
})

test('a filter narrows only the views that have it, and is kept for them', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, offers: EVERYWHERE, newIds: EVERYWHERE_NEW })
  await page.goto('./')
  await viewTab(page, 'All').check()
  await openFilters(page)
  await page.getByRole('radio', { name: '7 days' }).check()
  await page.getByLabel('Status').selectOption('INTERVIEW')
  await closeFilters(page)
  await expect(page.locator('.offer-title')).toHaveText(['Software Tester'])
  await expect(page.getByRole('button', { name: 'Filters (2)', exact: true })).toBeVisible()

  // The other views have neither, so they stay whole and count nothing on the button.
  for (const { view, line, titles } of VIEWS.slice(0, 3)) {
    await viewTab(page, view).check()
    await expect(page.locator('.offer-title')).toHaveText([...titles])
    await expect(statusLine(page)).toHaveText(line)
    await expect(page.getByRole('button', { name: 'Filters', exact: true })).toBeVisible()
  }
  await viewTab(page, 'All').check()
  await expect(page.locator('.offer-title')).toHaveText(['Software Tester'])
  await expect(statusLine(page)).toHaveText('1 of 6 offers')
})

test("opening an offer takes it off the New tab's count", async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW })
  await page.goto('./')
  const details = page.getByRole('complementary', { name: 'Offer details' })
  await expect(page.getByRole('radio', { name: 'New 2', exact: true })).toBeChecked()

  for (const [title, tab] of [['Senior QA Engineer', 'New 1'], ['QA Analyst', 'New']] as const) {
    const row = page.locator('.offer', { hasText: title })
    await expect(row.locator('.offer__age--new')).toBeVisible()
    await expect(row).toContainText('New')
    await row.click()
    await expect(details.getByRole('heading', { level: 2 })).toHaveText(title)
    await page.keyboard.press('Escape')
    await expect(details).toHaveCount(0)
    await expect(page.getByRole('radio', { name: tab, exact: true })).toBeChecked()
    await expect(row.locator('.offer__age--new')).toHaveCount(0)
    // Nor is it called new any more, for those who hear the row.
    await expect(row).not.toContainText('New')
  }
  // Still the last fetch's two, both read.
  await expect(statusLine(page)).toHaveText('2 new · fetched 2 h ago')
  await expect(page.locator('.offer')).toHaveCount(2)
})

test('an offer from the last fetch is in the New view even when it was published 30 h ago', async ({ page }) => {
  const late = offer('late', 'QA Lead', 'Late Corp', 70, 30)
  await mockSupabase(page, { now: FIXED_NOW, offers: [...OFFERS, late], newIds: [...NEW_IDS, late.external_id] })
  await page.goto('./')

  await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'QA Lead', 'QA Analyst'])
  await expect(statusLine(page)).toHaveText('3 new · fetched 2 h ago')
  await expect(page.getByRole('radio', { name: 'New 3', exact: true })).toBeChecked()
  await expect(page).toHaveTitle('(3) JOffers')
})

test('an offer from the last fetch with no publication date is in the New view', async ({ page }) => {
  const undated = OFFERS.find((o) => o.hoursAgo === null)!
  await mockSupabase(page, { now: FIXED_NOW, newIds: [undated.external_id] })
  await page.goto('./')

  await expect(page.locator('.offer-title')).toHaveText(['QA Automation Engineer'])
  // No date, so a dash for the age, still marked as new.
  await expect(page.locator('.offer__age--new')).toHaveText('New –')
})

test('an empty New view names the next fetch, and Show last 3 days widens it', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, newIds: [] })
  await page.goto('./')

  await expect(page.getByRole('heading', { name: 'No new offers in the last 24 hours' })).toBeVisible()
  await expect(list(page).getByText('Next full fetch today around 11:00')).toBeVisible()
  await expect(page).toHaveTitle('JOffers')
  await page.getByRole('button', { name: 'Show last 3 days' }).click()

  await expect(viewTab(page, 'All')).toBeChecked()
  await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  await expect(statusLine(page)).toHaveText('2 of 4 offers')
  await openFilters(page)
  await expect(page.getByRole('radio', { name: '3 days' })).toBeChecked()
})

test('a failed load says so in words, and Try again loads the list', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, failJobs: 1 })
  await page.goto('./')

  await expect(page.getByRole('alert')).toHaveText("Couldn't load offers. Check your connection.")
  expect(await page.evaluate(() => document.body.innerText)).not.toContain('statement timeout')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.offer')).toHaveCount(2)
})

test('phone density: the first card within 200 px, and at least 4 whole cards', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'phone', 'criterion 2 is a phone budget (Pixel 7)')
  // Eight new offers as the boards write them: some long titles, some salaries.
  const eight = [
    offer('n1', 'Senior QA Automation Engineer (Playwright, TypeScript)', 'Northwind Health', 88, 2, {
      salary_min: 22000, salary_max: 28000, salary_currency: 'PLN', salary_period: 'month',
    }),
    offer('n2', 'QA Engineer', 'Contoso', 81, 3, { salary_min: 140, salary_max: 160, salary_currency: 'PLN', salary_period: 'hour' }),
    offer('n3', 'Test Automation Engineer – API & SQL', 'Fabrikam Finance', 77, 4),
    offer('n4', 'Quality Assurance Specialist', 'Tailspin', 72, 5, {
      salary_min: 5000, salary_max: 6000, salary_currency: 'EUR', salary_period: 'month',
    }),
    offer('n5', 'QA Analyst', 'Litware', 66, 6),
    offer('n6', 'Manual and Automation Tester for a Healthcare SaaS Platform', 'Adventure Works', 61, 7),
    offer('n7', 'QA Engineer (B2B)', 'Wingtip', 55, 9),
    offer('n8', 'Software Tester', 'Proseware', 48, 12),
  ]
  await mockSupabase(page, { now: FIXED_NOW, offers: eight, newIds: eight.map((o) => o.external_id) })
  await page.goto('./')

  await expect(page.getByText('8 new · fetched 2 h ago')).toBeVisible()
  await expect(page.locator('.offer')).toHaveCount(8)
  const height = page.viewportSize()!.height
  const boxes = await page.locator('.offer').evaluateAll((cards) => cards.map((card) => card.getBoundingClientRect().toJSON()))
  expect(boxes[0].top, 'first card top').toBeLessThanOrEqual(200)
  expect(boxes.filter((box) => box.top >= 0 && box.bottom <= height).length, 'whole cards on screen').toBeGreaterThanOrEqual(4)
})

test('with nothing new and a failed board, the chip and Refresh are still there', async ({ page }) => {
  await mockSupabase(page, { now: FIXED_NOW, newIds: [] })
  await page.goto('./')

  await expect(statusLine(page)).toHaveText('0 new · fetched 2 h ago')
  await expect(page.getByRole('button', { name: 'Pracuj.pl failed' })).toBeVisible()
  const refresh = page.getByRole('button', { name: 'Refresh offers' })
  await expect(refresh).toBeVisible()
  // Nothing to review, so the tab carries no number.
  await expect(page.getByRole('radio', { name: 'New', exact: true })).toBeChecked()

  // A refresh reloads in place: no skeleton, the empty state stays up.
  const reloaded = page.waitForRequest((request) => request.url().includes('/rest/v1/jobs?'))
  await refresh.click()
  await reloaded
  await expect(list(page).getByText('Next full fetch today around 11:00')).toBeVisible()
  await expect(page.locator('.list-skeleton')).toHaveCount(0)
})

test('?view=new opens the New view and leaves the URL', async ({ page, baseURL }) => {
  await page.addInitScript(() =>
    localStorage.setItem('joffers-filters', JSON.stringify({ v: 3, view: 'all', window: 'any', minScore: 0, status: 'ALL', source: 'ALL', query: '', sort: 'score' })),
  )
  await mockSupabase(page, { now: FIXED_NOW })
  await page.goto('./?view=new')

  await expect(viewTab(page, 'New')).toBeChecked()
  await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  await expect(page).toHaveURL(new URL('./', baseURL).href)
})

test('an offer opened while saving fails counts as reviewed here, and is saved on the next load', async ({ page }) => {
  const supabase = await mockSupabase(page, { now: FIXED_NOW })
  // Registered last, so it answers before the mock: the Reviewed write fails.
  const RPC = '**/rest/v1/rpc/save_offer_tracking'
  await page.route(RPC, (route) => route.fulfill({ status: 503, contentType: 'application/json', body: '{"message":"offline"}' }))
  await page.goto('./')

  const acme = page.locator('.offer', { hasText: 'Senior QA Engineer' })
  await expect(acme).toHaveClass(/offer--unread/)
  await expect(page).toHaveTitle('(2) JOffers')
  await acme.click()
  await expect(page.getByRole('complementary', { name: 'Offer details' })).toBeVisible()
  await page.keyboard.press('Escape')

  // Not saved, but no longer unread on this device: the yellow tag goes, and the tab's count drops.
  await expect(acme).not.toHaveClass(/offer--unread/)
  await expect(acme.locator('.offer__age--new')).toHaveCount(0)
  await expect(page.getByRole('radio', { name: 'New 1', exact: true })).toBeChecked()
  await expect(page).toHaveTitle('(1) JOffers')
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem('joffers-seen') ?? '[]'))).toEqual([OFFERS[1].external_id])

  await page.unroute(RPC)
  await page.reload()
  await expect.poll(() => supabase.rpcCalls).toEqual([
    { p_external_id: OFFERS[1].external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
  ])
  await expect(acme).not.toHaveClass(/offer--unread/)
  await expect(page.getByRole('radio', { name: 'New 1', exact: true })).toBeChecked()
  await expect.poll(() => page.evaluate(() => localStorage.getItem('joffers-seen'))).toBe('[]')
})

test('potentially remote offers stay out of the list until asked for, with their reason', async ({ page }) => {
  const hint = 'Hybrid in Gdańsk, fully remote work also possible'
  const maybe = offer('maybe', 'Test Analyst', 'Hybrid Co', 90, 1, { location: 'Gdańsk', remote_hint: hint })
  await mockSupabase(page, { now: FIXED_NOW, offers: [...OFFERS, maybe], newIds: [...NEW_IDS, maybe.external_id] })
  await page.goto('./')

  await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  await statusLine(page).getByRole('button', { name: '+1 potentially remote' }).click()
  await expect(page.locator('.offer-title')).toHaveText(['Test Analyst', 'Senior QA Engineer', 'QA Analyst'])
  await expect(statusLine(page)).toHaveText('3 new · fetched 2 h ago')
  // The button is gone, so the line it was in has the focus.
  await expect(statusLine(page)).toBeFocused()
  await expect(page.locator('.offer').first()).toContainText('Potentially remote')
  await page.locator('.offer').first().click()
  await expect(page.getByText(`“${hint}”`.replace('“', '„'))).toBeVisible()
})

test('the best match to start with is one the list shows', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop', 'Next steps are beside the list on desktop only')
  const maybe = offer('maybe', 'Test Analyst', 'Hybrid Co', 90, 1, { remote_hint: 'fully remote possible' })
  await mockSupabase(page, { now: FIXED_NOW, offers: [maybe, ...OFFERS], newIds: [...NEW_IDS, maybe.external_id] })
  await page.goto('./')
  await expect(statusLine(page)).toContainText('2 of 3 offers')

  await page.getByRole('button', { name: 'Start with the best match' }).click()
  await expect(page.getByRole('complementary').getByRole('heading', { level: 2 })).toHaveText('Senior QA Engineer')
  await expect(page.locator('.offer--selected')).toContainText('Senior QA Engineer')
})

// A board that failed has its chip on the line, which then takes two rows of text. The chips of the
// filters that are on come right below the line.
for (const healthy of [true, false]) {
  test(`the potentially remote button is a full target on touch, ${healthy ? 'alone on its line' : 'beside a failed board'}`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'phone', 'a mouse needs no more than the text')
    const maybe = offer('maybe', 'Test Analyst', 'Hybrid Co', 90, 1, { remote_hint: 'fully remote possible' })
    await page.addInitScript(() => localStorage.setItem('joffers-filters', JSON.stringify({ v: 3, view: 'new', minScore: 50 })))
    await mockSupabase(page, { now: FIXED_NOW, offers: [maybe, ...OFFERS], newIds: [...NEW_IDS, maybe.external_id], healthy })
    await page.goto('./')
    const button = statusLine(page).getByRole('button')
    expect((await statusLine(page).boundingBox())!.height > 30).toBe(!healthy)
    // Which rows of pixels a tap on the button's middle would hit, whatever is drawn there.
    const rows = await button.evaluate((element) => {
      const box = element.getBoundingClientRect()
      return Array.from({ length: 120 }, (_, i) => box.top - 50 + i)
        .filter((y) => document.elementFromPoint(box.left + box.width / 2, y) === element)
    })
    expect(rows.length).toBeGreaterThanOrEqual(43)
    // All of them its own line's: none of the tabs above it, none of the chips below.
    const line = (await page.locator('.batch').boundingBox())!
    expect((await page.locator('.filter-chips').boundingBox())!.y).toBeCloseTo(line.y + line.height, 0)
    expect(rows[0]).toBeGreaterThanOrEqual(line.y)
    expect(rows.at(-1)).toBeLessThanOrEqual(line.y + line.height)
  })
}

test.describe('the narrowest phones, in Polish', () => {
  test.use({ locale: 'pl-PL', viewport: { width: 320, height: 640 } })

  test('the tabs keep apart from each other and from Filters', async ({ page }) => {
    const fresh = Array.from({ length: 12 }, (_, i) => offer(`n${i}`, `Tester ${i}`, 'Acme', 60, 3))
    const made = Array.from({ length: 3 }, (_, i) => offer(`cv${i}`, `QA ${i}`, 'Beta', 50, 30, { application_status: 'REVIEW', cv_state: 'ready' }))
    await mockSupabase(page, { now: FIXED_NOW, offers: [...fresh, ...made], newIds: fresh.map((o) => o.external_id) })
    await page.goto('./')
    await expect(page.locator('.views__label')).toHaveText(['Nowe 12', 'CV 3', 'Wysłane', 'Wszystkie'])

    // The words themselves: a label's box can be narrower than its text.
    const words = await page.locator('.views__label').evaluateAll((labels) => labels.map((label) => {
      const range = document.createRange()
      range.selectNodeContents(label)
      return range.getBoundingClientRect().toJSON()
    }))
    const filters = (await page.getByRole('button', { name: /^Filtry/ }).boundingBox())!
    const starts = [...words.slice(1).map((word) => word.left), filters.x]
    for (const [index, word] of words.entries()) {
      expect(starts[index] - word.right, `after tab ${index + 1}`).toBeGreaterThanOrEqual(index < 3 ? 6 : 0)
    }
  })
})

test('the CVs view counts the ones that could not be made', async ({ page }) => {
  const failed = offer('failed', 'QA Engineer', 'Failed', 55, 30, { application_status: 'REVIEW', cv_state: 'failed' })
  await mockSupabase(page, { now: FIXED_NOW, offers: [failed] })
  await page.goto('./')
  await viewTab(page, 'CVs').check()
  await expect(page.locator('.offer')).toContainText('CV failed')
  await expect(statusLine(page)).toHaveText('0 ready · 0 in the queue · 1 failed')
})

for (const { name, query, message } of [
  { name: 'with a mark', query: '&mark=applied', message: 'This offer is no longer in the list, so nothing was saved.' },
  { name: 'without a mark', query: '', message: 'This offer is no longer in the list.' },
]) {
  test(`a link ${name} to an offer that is gone says so and leaves the URL`, async ({ page, baseURL }) => {
    const supabase = await mockSupabase(page, { now: FIXED_NOW })
    await page.goto(`./?offer=${encodeURIComponent('https://board.test/gone')}${query}`)

    await expect(page.locator('.ui-toast__message')).toHaveText(message)
    await expect(page).toHaveURL(new URL('./', baseURL).href)
    // The next offer opened is only opened.
    await page.locator('.offer', { hasText: 'Senior QA Engineer' }).click()
    await expect.poll(() => supabase.rpcCalls).toEqual([
      { p_external_id: OFFERS[1].external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
    ])
  })
}

test("the e-mail's Applied link marks the offer Applied, with Undo", async ({ page }) => {
  const supabase = await mockSupabase(page, { now: FIXED_NOW })
  const target = OFFERS[1]
  await page.goto(`./?offer=${encodeURIComponent(target.external_id)}&mark=applied`)

  await expect(page.locator('.ui-toast__message')).toHaveText('Status: Applied')
  await expect(page.getByRole('button', { name: 'Undo' })).toBeVisible()
  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual(
    expect.objectContaining({ p_external_id: target.external_id, p_status: 'APPLIED' }),
  )
  await expect(page).not.toHaveURL(/mark=/)
})

test("the e-mail's skip link marks the offer Not for me and saves the reason", async ({ page }) => {
  const supabase = await mockSupabase(page, { now: FIXED_NOW })
  const target = OFFERS[1]
  await page.goto(`./?offer=${encodeURIComponent(target.external_id)}&mark=skip&reason=rate`)

  await expect(page.locator('.ui-toast__message')).toHaveText('Status: Not for me')
  await expect.poll(() => supabase.rpcCalls).toContainEqual({ p_external_id: target.external_id, p_reason: 'rate' })
  expect(supabase.rpcCalls).toContainEqual(
    expect.objectContaining({ p_external_id: target.external_id, p_status: 'DISMISSED' }),
  )
  await expect(page).not.toHaveURL(/mark=|reason=/)
})

test("the Monday e-mail's reply link moves the offer to Interview", async ({ page }) => {
  const supabase = await mockSupabase(page, { now: FIXED_NOW })
  const target = OFFERS[1]
  await page.goto(`./?offer=${encodeURIComponent(target.external_id)}&mark=interview`)

  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual(
    expect.objectContaining({ p_external_id: target.external_id, p_status: 'INTERVIEW' }),
  )
})

test("the e-mail's CV link asks for the CV at once and marks the offer read", async ({ page }) => {
  const supabase = await mockSupabase(page, { now: FIXED_NOW })
  const target = OFFERS[1]
  await page.goto(`./?offer=${encodeURIComponent(target.external_id)}&mark=cv`)

  await expect(page.locator('.ui-toast__message')).toHaveText('CV in the queue. You get an e-mail when it is ready.')
  await expect(page.getByRole('complementary', { name: 'Offer details' })).toContainText('In the queue.')
  await expect.poll(() => supabase.rpcCalls).toEqual([
    { p_external_id: target.external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
  ])
  expect(supabase.cvRequests).toEqual([target.external_id])
  await expect(page).not.toHaveURL(/mark=/)
})

test("the e-mail's CV link leaves a status set earlier alone", async ({ page }) => {
  const target = OFFERS[1]
  const offers = OFFERS.map((o) => (o === target ? { ...o, application_status: 'INTERESTED' } : o))
  const supabase = await mockSupabase(page, { now: FIXED_NOW, offers })
  await page.goto(`./?offer=${encodeURIComponent(target.external_id)}&mark=cv`)

  await expect.poll(() => supabase.cvRequests).toEqual([target.external_id])
  await expect(page.locator('.ui-toast__message')).toHaveText('CV in the queue. You get an e-mail when it is ready.')
  await expect(page.getByRole('complementary', { name: 'Offer details' }).getByLabel('Status')).toHaveValue('INTERESTED')
  expect(supabase.rpcCalls).toEqual([])
})

test("the Monday e-mail's Add link approves the company and says so", async ({ page }) => {
  const supabase = await mockSupabase(page, { now: FIXED_NOW })
  await page.goto('./?company=ashby%2Fkyotu&decision=approve')

  await expect(page.locator('.ui-toast__message')).toHaveText('Added Kyotu Technology: its QA offers are read from now on')
  expect(supabase.rpcCalls).toContainEqual({ p_ats: 'ashby', p_slug: 'kyotu', p_approve: true })
  await expect(page).not.toHaveURL(/decision=/)
})
