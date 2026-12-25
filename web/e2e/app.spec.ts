import { expect, test } from '@playwright/test'
import { closeFilters, openFilters, search, statusLine, viewTab } from './filters'
import { analysed, mockSupabase, offer, OWNER, signIn } from './supabase-mock'

test('signed-out visitor can request a sign-in link', async ({ page }) => {
  const supabase = await mockSupabase(page)
  await page.goto('./')

  await page.getByLabel('Email').fill(OWNER.email)
  await page.getByRole('button', { name: 'Send sign-in link' }).click()

  await expect(page.getByRole('status')).toContainText(`sent a sign-in link to ${OWNER.email}`)
  expect(supabase.otpRequests[0]).toMatchObject({ email: OWNER.email })
})

test('signed-in account without membership gets no data', async ({ page }) => {
  await mockSupabase(page, { member: false })
  await signIn(page)
  await page.goto('./')

  await expect(page.getByText("This account doesn't have access yet.")).toBeVisible()
  await expect(page.locator('.offers')).toHaveCount(0)
})

test("defaults to the last fetch's new offers, best score first and marked as new", async ({ page }) => {
  await mockSupabase(page)
  await signIn(page)
  await page.goto('./')

  const titles = page.locator('.offer-title')
  await expect(titles).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  // The age is the yellow tag; the word New in it is for screen readers.
  await expect(page.locator('.offer__age')).toHaveText(['New 3 h', 'New 10 h'])
  await expect(page.locator('.offer__age--new')).toHaveCount(2)
  await expect(page.locator('.offer').first()).toContainText('20 000–25 000 PLN/month')
  await expect(page.getByRole('radio', { name: 'New 2', exact: true })).toBeChecked()
  await expect(statusLine(page)).toHaveText('2 new · fetched 2 h ago')
  await page.getByRole('button', { name: 'Pracuj.pl failed' }).click()
  await expect(page.getByRole('dialog', { name: 'Sources' })).toContainText('Blocked by the board (403)')
})

test('filters by time window, score, source and text, and remembers them', async ({ page }) => {
  await mockSupabase(page)
  await signIn(page)
  await page.goto('./')

  await viewTab(page, 'All').check()
  await expect(page.locator('.offer')).toHaveCount(4)

  await openFilters(page)
  await expect(page.getByRole('radio', { name: 'Any time' })).toBeChecked()
  await page.getByRole('radio', { name: '24 h' }).check()
  await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  // Five days old, so in; the one with no date stays out.
  await page.getByRole('radio', { name: '7 days' }).check()
  await expect(page.locator('.offer-title')).toHaveText(['Test Engineer', 'Senior QA Engineer', 'QA Analyst'])

  await page.getByRole('radio', { name: '65+' }).check()
  await expect(page.locator('.offer-title')).toHaveText(['Test Engineer', 'Senior QA Engineer'])

  await page.getByRole('radio', { name: 'Any score' }).check()
  await page.getByLabel('Source').selectOption('No Fluff Jobs')
  await expect(page.locator('.offer-title')).toHaveText(['QA Analyst'])

  await page.getByLabel('Source').selectOption('ALL')
  await closeFilters(page)
  await search(page, 'gamma')
  await expect(page.locator('.offer-title')).toHaveText(['Test Engineer'])

  await page.reload()
  await expect(viewTab(page, 'All')).toBeChecked()
  await expect(page.locator('.offer-title')).toHaveText(['Test Engineer'])
  await openFilters(page)
  await expect(page.getByLabel('Search title or company')).toHaveValue('gamma')
  await expect(page.getByRole('radio', { name: '7 days' })).toBeChecked()
})

test('saves application status, quoted rate and notice period', async ({ page }) => {
  const supabase = await mockSupabase(page)
  await signIn(page)
  await page.goto('./')

  await page.getByRole('link', { name: /Senior QA Engineer/ }).click()
  const details = page.getByRole('complementary', { name: 'Offer details' })
  await expect(details.getByText('Full description of Senior QA Engineer.')).toBeVisible()
  await expect(details.getByRole('list', { name: 'Matched keywords' }).getByRole('listitem')).toHaveText(['playwright', 'typescript'])

  await details.getByLabel('Status').selectOption('APPLIED')
  await details.getByLabel('Rate you quoted').fill('140 PLN/h B2B')
  await details.getByLabel('Notice period you gave').fill('1 month')
  await details.getByRole('button', { name: 'Save' }).click()

  await expect(details.getByRole('status')).toHaveText('Saved.')
  expect(supabase.rpcCalls).toEqual([{
    p_external_id: 'https://board.test/acme',
    p_status: 'REVIEW',
    p_rate: '',
    p_notice: '',
  }, {
    p_external_id: 'https://board.test/acme',
    p_status: 'APPLIED',
    p_rate: '',
    p_notice: '',
  }, {
    p_external_id: 'https://board.test/acme',
    p_status: 'APPLIED',
    p_rate: '140 PLN/h B2B',
    p_notice: '1 month',
  }])

  // On a phone the details cover the list; go back to check the list updated.
  const back = details.getByRole('button', { name: 'Back to list' })
  if (await back.isVisible()) await back.click()
  await expect(page.getByRole('link', { name: /Senior QA Engineer/ })).toContainText('Applied')
})

test('a row shows the rate per hour, the requirements met and the reasons against', async ({ page }) => {
  const rows = [
    offer('fits', 'API Tester', 'Fits', 50, 1, {
      salary_min: 140, salary_max: 170, salary_currency: 'PLN', salary_period: 'hour',
      ...analysed('strong', [
        ['API testing', 'yes', true], ['SQL', 'yes', true], ['Playwright', 'yes'], ['English', 'yes'], ['CI/CD', 'partial'], ['Cypress', 'no'],
      ]),
    }),
    offer('scored', 'QA Specialist', 'Scored', 75, 2, {
      salary_min: 45000, salary_max: 60000, salary_currency: 'EUR', salary_period: 'year',
    }),
    offer('against', 'Test Lead', 'Against', 90, 3, {
      blockers: JSON.stringify([['wymagany niemiecki', 'German C1'], ['dni w biurze', '2 days a week in the office']]),
    }),
    offer('sent', 'QA Engineer', 'Sent', 85, 4, {
      application_status: 'APPLIED', applied_at: new Date().toISOString(),
      ...analysed('strong', [['SQL', 'yes']]), blockers: JSON.stringify([['hybryda', 'hybrid model']]),
    }),
  ]
  await mockSupabase(page, { offers: rows, newIds: rows.map((row) => row.external_id) })
  await signIn(page)
  await page.goto('./')

  // Best match: a good fit first and the ones with a reason against last, whatever their scores.
  await expect(page.locator('.offer-title')).toHaveText(['API Tester', 'QA Specialist', 'Test Lead', 'QA Engineer'])
  const row = (title: string) => page.locator('.offer', { hasText: title })

  const fits = row('API Tester')
  await expect(fits.getByText('4/6', { exact: true })).toBeVisible()
  await expect(fits).toHaveAccessibleName(/You meet 4 of 6 requirements/)
  await expect(fits).not.toContainText('points')
  await expect(fits.locator('.offer__meta')).toHaveText('Fits · B2B · JustJoin.IT')
  // Already an hourly rate in PLN: said once, without "≈".
  await expect(fits.locator('.offer__pay')).toHaveText('140–170 PLN/h')

  const scored = row('QA Specialist')
  await expect(scored.locator('.offer__match')).toHaveText('75 points')
  await expect(scored.locator('.offer__amount')).toHaveText('≈ 98–131 PLN/h')
  await expect(scored.locator('.offer__listed')).toHaveText('45 000–60 000 EUR/year')

  const against = row('Test Lead')
  await expect(against).toContainText('Needs another language · Days in the office')
  await expect(against.locator('.offer__pay')).toHaveText('No salary listed')

  // Sent: only the answer matters now.
  const sent = row('QA Engineer')
  await expect(sent.locator('.ui-status-pill')).toHaveText('Applied')
  await expect(sent.locator('.offer__match')).toHaveCount(0)
  await expect(sent).not.toContainText('Hybrid')
})

test('a Not for me offer goes to the end, whatever the sort', async ({ page }) => {
  const supabase = await mockSupabase(page)
  await signIn(page)
  await page.goto('./')
  await viewTab(page, 'All').check()
  const titles = page.locator('.offer-title')
  await expect(titles).toHaveText(['Test Engineer', 'Senior QA Engineer', 'QA Analyst', 'QA Automation Engineer'])

  await page.getByRole('link', { name: /Senior QA Engineer/ }).click()
  const details = page.getByRole('complementary', { name: 'Offer details' })
  await details.getByRole('button', { name: 'Not for me' }).click()
  await expect(details.getByRole('heading', { level: 2 })).toHaveText('QA Analyst')
  await page.keyboard.press('Escape')
  await expect(details).toHaveCount(0)

  await expect(titles).toHaveText(['Test Engineer', 'QA Analyst', 'QA Automation Engineer', 'Senior QA Engineer'])
  await expect(page.locator('.offer').last().locator('.ui-status-pill')).toHaveText('Not for me')
  await expect.poll(() => supabase.rpcCalls).toContainEqual(
    expect.objectContaining({ p_external_id: 'https://board.test/acme', p_status: 'DISMISSED' }),
  )

  // It is the newest of them, and still last.
  await openFilters(page)
  await page.getByLabel('Sort').selectOption('newest')
  await expect(titles).toHaveText(['QA Analyst', 'Test Engineer', 'QA Automation Engineer', 'Senior QA Engineer'])
})

test('a database without the analysis columns still loads the list', async ({ page }) => {
  const supabase = await mockSupabase(page, { oldColumns: true })
  const lists: (string | null)[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.pathname === '/rest/v1/jobs' && request.method() === 'GET' && !url.searchParams.has('external_id')) {
      lists.push(url.searchParams.get('select'))
    }
  })
  await signIn(page)
  await page.goto('./')

  await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  await expect(page.locator('.offer__match').first()).toHaveText('75 points')
  await expect(page.getByRole('alert')).toHaveCount(0)
  // Asked for the new columns first, then once more without them.
  expect(lists).toHaveLength(2)
  expect(lists[0]).toMatch(/fit,blockers,cv_state/)
  expect(lists[1]).not.toMatch(/fit|blockers|cv_state/)

  await page.getByRole('link', { name: /Senior QA Engineer/ }).click()
  await expect(page.getByText('Full description of Senior QA Engineer.')).toBeVisible()
  await expect.poll(() => supabase.rpcCalls).toContainEqual(expect.objectContaining({ p_status: 'REVIEW' }))
})
