import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { closeFilters, filtersSheet, openFilters, search, viewTab } from './filters'
import { analysed, mockSupabase, offer, signIn } from './supabase-mock'

// WCAG 2.2 AA (plan §1 #5): each view of the list and every kind of offer details in light and
// dark, on desktop and phone, with sheets and toasts open; the landing, the demo and the
// privacy page (P8), signed out.

const daysAgo = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString()

// Every kind of row and of details: each verdict, CV state and answer, a reason against, a
// potentially remote one, and one turned down.
const MIXED = [
  offer('ready', 'QA Engineer (API)', 'Northwind', 70, 5, {
    salary_min: 140, salary_max: 170, salary_currency: 'PLN', salary_period: 'hour', cv_state: 'ready',
    ...analysed('strong', [
      ['3+ years in software testing', 'yes', true], ['Postman', 'yes', true], ['SQL', 'yes'], ['English B2+', 'yes'],
      ['Contract tests', 'partial'], ['JMeter', 'no', true],
    ], { nice: ['healthcare'], same_as: 'QA Analyst — Tundra', message: 'Hello, I test REST APIs in Postman every day.',
      message_check: ['Selenium'], cv_error: 'Timed out.' }),
  }),
  offer('medium', 'Manual Tester with SQL', 'Tundra', 64, 6, {
    cv_state: 'failed', ...analysed('medium', [['SQL', 'yes', true], ['SOAP', 'partial'], ['JMeter', 'no']], { cv_error: 'Timed out.' }),
  }),
  offer('against', 'QA Specialist', 'Kite', 66, 8, {
    blockers: JSON.stringify([['wymagany niemiecki', 'Deutschkenntnisse (C1)'], ['stawka do ok. 95 zł/h', '']]),
  }),
  offer('queued', 'Test Analyst', 'Osprey', 61, 20, {
    application_status: 'REVIEW', cv_state: 'requested', ...analysed('weak', [['Tosca', 'no', true], ['English', 'yes']]),
  }),
  offer('maybe', 'Quality Specialist', 'Lumen', 59, 21, { remote_hint: 'full remote possible' }),
  offer('interview', 'API Tester', 'Cedar', 58, 300, { application_status: 'INTERVIEW', applied_at: daysAgo(12) }),
  offer('rejected', 'Quality Engineer', 'Birch', 52, 500, { application_status: 'REJECTED', applied_at: daysAgo(20) }),
  offer('applied', 'QA Engineer, Payments', 'Maple', 50, 260, { application_status: 'APPLIED', applied_at: daysAgo(9) }),
  offer('dismissed', 'Software Tester', 'Raven', 41, 23, { application_status: 'DISMISSED' }),
]
const MIXED_NEW = MIXED.filter((row) => (row.hoursAgo ?? 99) <= 24).map((row) => row.external_id)

// Waits for transitions in flight (a sheet sliding in) so axe sees the settled state.
// Endless ones (a spinner, the skeleton shimmer) are skipped.
async function settle(page: Page) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getComputedTiming().endTime !== Infinity)
        .map((animation) => animation.finished.catch(() => undefined)),
    ),
  )
}

async function expectAccessible(page: Page, state: string) {
  await settle(page)
  const { violations } = await new AxeBuilder({ page }).analyze()
  const serious = violations
    .filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    .map((violation) =>
      [
        `${violation.id} (${violation.impact}): ${violation.help}`,
        ...violation.nodes.slice(0, 5).map((node) => `  ${node.target.join(' ')}\n    ${node.failureSummary?.replace(/\n/g, '\n    ')}`),
      ].join('\n'),
    )
  expect(serious, `axe, ${state}`).toEqual([])
}

async function openDetails(page: Page, title: string) {
  await page.locator('.offer', { hasText: title }).click()
  const details = page.getByRole('complementary', { name: 'Offer details' })
  await expect(details.getByText(`Full description of ${title}.`)).toBeVisible()
  return details
}

// Whether two boxes overlap at all (touching edges don't count).
async function overlaps(a: Locator, b: Locator): Promise<boolean> {
  const [boxA, boxB] = [await a.boundingBox(), await b.boundingBox()]
  if (!boxA || !boxB) return false
  return boxA.x < boxB.x + boxB.width && boxB.x < boxA.x + boxA.width
    && boxA.y < boxB.y + boxB.height && boxB.y < boxA.y + boxA.height
}

test.describe('signed in', () => {
  test.beforeEach(async ({ page }) => {
    await signIn(page)
  })

  for (const scheme of ['light', 'dark'] as const) {
    test.describe(`${scheme} scheme`, () => {
      test.use({ colorScheme: scheme })

      test('the offer list, its filters and the sources sheet', async ({ page }) => {
        test.slow()
        await mockSupabase(page)
        await page.goto('./')
        await expect(page.locator('.offer').first()).toBeVisible()
        await expectAccessible(page, 'list')

        await openFilters(page)
        await expectAccessible(page, 'filters sheet')
        await filtersSheet(page).getByRole('radio', { name: '65+' }).check()
        await closeFilters(page)
        await search(page, 'qa')
        // Filters on: the badge on the button, and a chip for each filter out of sight.
        await expect(page.getByRole('button', { name: 'Clear all' })).toBeVisible()
        await expectAccessible(page, 'filters on')

        await page.getByRole('button', { name: 'Pracuj.pl failed' }).click()
        const sources = page.getByRole('dialog', { name: 'Sources' })
        await expect(sources).toBeVisible()
        for (const summary of await sources.locator('summary').all()) await summary.click()
        await expectAccessible(page, 'sources sheet')
      })

      test('each view, with every kind of row, and the filters of the longest', async ({ page }) => {
        test.slow()
        await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
        await page.goto('./')
        // New and All leave the potentially remote offer behind its button.
        for (const [view, rows] of [['New', 5], ['CVs', 3], ['Applied', 3], ['All', 8]] as const) {
          await viewTab(page, view).check()
          await expect(page.locator('.offer')).toHaveCount(rows)
          await expectAccessible(page, `${view} view`)
        }
        await page.getByRole('button', { name: '+1 potentially remote' }).click()
        await expect(page.locator('.offer')).toHaveCount(9)
        await expectAccessible(page, 'potentially remote shown')

        await openFilters(page)
        await expect(filtersSheet(page).getByLabel('Status')).toBeVisible()
        await expectAccessible(page, 'filters sheet of the All view')
      })

      test('an analysed offer with a CV ready to send', async ({ page }) => {
        await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
        await page.goto('./')
        const details = await openDetails(page, 'QA Engineer (API)')
        await expect(details.getByRole('heading', { name: /^You meet 4 of 6 requirements/ })).toBeVisible()
        await expect(details.getByRole('button', { name: 'Save the PDF' })).toBeEnabled()
        await expect(details.getByRole('heading', { name: 'Message to the recruiter' })).toBeVisible()
        await expectAccessible(page, 'analysed offer')

        await details.getByText('What changed in it').click()
        await expect(details.getByRole('button', { name: 'Make it again' })).toBeVisible()
        await details.getByText('Score 70 / 100').click()
        await expect(details.getByRole('list', { name: 'Score breakdown' })).toBeVisible()
        await expectAccessible(page, 'analysed offer, unfolded')
      })

      test('an offer with reasons against it, a CV in the queue and one that failed', async ({ page }) => {
        test.slow()
        await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
        await page.goto('./')
        const details = await openDetails(page, 'QA Specialist')
        await expect(details.getByRole('heading', { name: 'Check before applying' })).toBeVisible()
        await expect(details.getByRole('button', { name: 'Make a CV' })).toBeVisible()
        await expectAccessible(page, 'reasons against')

        for (const [title, state] of [['Test Analyst', 'In the queue.'], ['Manual Tester with SQL', "The CV couldn't be made."]]) {
          await page.keyboard.press('Escape')
          await expect(details).toBeHidden()
          await openDetails(page, title)
          await expect(details.getByText(state)).toBeVisible()
          await expectAccessible(page, state)
        }
      })

      test('a sent offer and its question, before and after an answer', async ({ page }) => {
        await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
        await page.goto('./')
        await viewTab(page, 'Applied').check()
        const details = await openDetails(page, 'QA Engineer, Payments')
        await expect(details.getByRole('heading', { name: 'Any answer?' })).toBeVisible()
        await expectAccessible(page, 'sent offer')
        const interview = details.getByRole('button', { name: 'Interview' })
        await interview.click()
        await expect(interview).toHaveAttribute('aria-pressed', 'true')
        await expectAccessible(page, 'sent offer, answered')
      })

      test('the offer details, unfolded, with a toast', async ({ page }) => {
        test.slow()
        await mockSupabase(page)
        await page.goto('./')
        const details = await openDetails(page, 'Senior QA Engineer')
        await expectAccessible(page, 'details')

        // Everything open at once: the zero rows, the tracking form (Applied unfolds it), and
        // the status toast.
        await details.getByText(/categories with no points/).click()
        await details.getByLabel('Status').selectOption('APPLIED')
        const toast = page.locator('.ui-toast')
        await expect(toast).toBeVisible()
        await expectAccessible(page, 'details unfolded, with a toast')
      })

      test('the empty views', async ({ page }) => {
        await mockSupabase(page, { newIds: [] })
        await page.goto('./')
        for (const [view, title] of [
          ['New', 'No new offers in the last 24 hours'],
          ['CVs', 'No CVs waiting'],
          ['Applied', 'No applications yet'],
        ] as const) {
          await viewTab(page, view).check()
          await expect(page.getByRole('heading', { name: title })).toBeVisible()
          await expectAccessible(page, `empty ${view} view`)
        }
      })
    })
  }
})

// Focus is never hidden behind the action bar or a toast (WCAG 2.4.11, §2.6). The worst case:
// Save scrolled to just under the toast's top edge, the field before it in view.
test('phone: focus never lands under the action bar or a toast', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'phone', 'the action bar and the full-width toast are the phone layout')
  await mockSupabase(page, { offers: MIXED, newIds: MIXED_NEW })
  await signIn(page)
  await page.goto('./')
  // An analysed offer: long enough above the form for Save to reach the toast's place.
  const details = await openDetails(page, 'QA Engineer (API)')
  await details.getByLabel('Status').selectOption('APPLIED')
  await details.getByLabel('Rate you quoted').fill('140 PLN/h B2B')
  // The toast last, so it is still up while the focus moves; settled, so its box is final.
  await details.getByLabel('Status').selectOption('INTERVIEW')
  const toast = page.locator('.ui-toast')
  await expect(toast).toContainText('Status: Interview')
  await settle(page)

  const save = details.getByRole('button', { name: 'Save', exact: true })
  const toastTop = (await toast.boundingBox())!.y
  const saveTop = (await save.boundingBox())!.y
  await details.evaluate((element, by) => element.scrollBy({ top: by }), saveTop - (toastTop + 6))
  expect(await overlaps(save, toast), 'set-up: Save starts under the toast').toBe(true)
  await details.getByLabel('Notice period you gave').evaluate((field: HTMLElement) => field.focus({ preventScroll: true }))

  await page.keyboard.press('Tab')
  await expect(save).toBeFocused()
  await expect(toast).toBeVisible()
  expect(await overlaps(save, page.locator('.action-bar')), 'Save under the action bar').toBe(false)
  expect(await overlaps(save, toast), 'Save under the toast').toBe(false)
  // And on screen, below the sticky header.
  expect((await save.boundingBox())!.y).toBeGreaterThanOrEqual(56)
})

test.describe('public pages', () => {
  for (const scheme of ['light', 'dark'] as const) {
    test.describe(`${scheme} scheme`, () => {
      test.use({ colorScheme: scheme })

      test('the landing, with the sign-in card sent', async ({ page }) => {
        await mockSupabase(page)
        await page.goto('./')
        await page.locator('.phone-mock__device').waitFor()
        await page.locator('.how__grid').waitFor()
        await expectAccessible(page, 'landing')

        await page.getByLabel('Email').fill('owner@example.com')
        await page.getByRole('button', { name: 'Send sign-in link' }).click()
        await expect(page.getByRole('status')).toContainText('sent a sign-in link')
        await expectAccessible(page, 'landing, link sent')
      })

      test('the demo, list and details', async ({ page }) => {
        await mockSupabase(page)
        await page.goto('./demo')
        await expect(page.locator('.offer').first()).toBeVisible()
        await expectAccessible(page, 'demo list')
        await page.locator('.offer').first().click()
        const details = page.getByRole('complementary', { name: 'Offer details' })
        await expect(details.getByRole('heading', { level: 2 })).toBeVisible()
        await expect(details.getByText('Total 92 / 100')).toBeAttached()
        await expectAccessible(page, 'demo details')
      })

      test('the privacy page', async ({ page }) => {
        await mockSupabase(page)
        await page.goto('./privacy/')
        await expect(page.getByRole('heading', { level: 1, name: 'Privacy policy' })).toBeVisible()
        await expectAccessible(page, 'privacy')
      })
    })
  }
})
