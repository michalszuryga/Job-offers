import { expect, test, type Page } from '@playwright/test'
import { mockSupabase, OFFERS, signIn, type MockOffer } from './supabase-mock'

// Status changes from the details (plan §4.9): optimistic, through the one write queue, then
// a toast with Undo. A status saves the moment it is picked; Save is for the rate and notice.
const ACME = OFFERS.find((o) => o.title === 'Senior QA Engineer')!
// After Acme in the default New view (by score), and the last offer there.
const BETA = OFFERS.find((o) => o.title === 'QA Analyst')!

const details = (page: Page) => page.getByRole('complementary', { name: 'Offer details' })
const card = (page: Page, title: string) => page.locator('.offer', { hasText: title })
const toast = (page: Page) => page.locator('.ui-toast')
const title = (page: Page) => details(page).getByRole('heading', { level: 2 })
const offerUrl = (id: string) => new RegExp(`[?&]offer=${encodeURIComponent(id)}`)

// The database as it stands, with Acme changed.
const withAcme = (change: Partial<MockOffer>) => OFFERS.map((o) => (o === ACME ? { ...o, ...change } : o))

// The list's order, e.g. to see an offer sink to its end.
const titles = (page: Page) => page.locator('.offer-title')
const pill = (page: Page, title: string) => card(page, title).locator('.ui-status-pill')
// Reviewed has no pill: the row has only lost its yellow tag and its weight.
async function expectReviewed(page: Page, title: string) {
  await expect(card(page, title)).toBeVisible()
  await expect(pill(page, title)).toHaveCount(0)
  await expect(card(page, title)).not.toHaveClass(/offer--unread/)
}

async function openAcme(page: Page) {
  await page.goto('./')
  await card(page, 'Senior QA Engineer').click()
  await expect(details(page).getByRole('heading', { level: 2 })).toHaveText('Senior QA Engineer')
}

test.beforeEach(async ({ page }) => {
  await signIn(page)
})

test('Interested keeps the saved rate, and Undo puts Reviewed back', async ({ page }) => {
  const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'REVIEW', applied_rate: '120 PLN/h B2B' }) })
  await openAcme(page)
  const status = details(page).getByLabel('Status')
  await expect(status).toHaveValue('REVIEW')

  await status.selectOption('INTERESTED')
  await expect(status).toHaveValue('INTERESTED')
  await expect(toast(page)).toContainText('Status: Interested')
  await expect(pill(page, 'Senior QA Engineer')).toHaveText('Interested')
  await expect.poll(() => supabase.rpcCalls).toEqual([
    { p_external_id: ACME.external_id, p_status: 'INTERESTED', p_rate: '120 PLN/h B2B', p_notice: '' },
  ])
  // Never moves on to another offer.
  await expect(details(page).getByRole('heading', { level: 2 })).toHaveText('Senior QA Engineer')

  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(status).toHaveValue('REVIEW')
  await expect(toast(page)).toContainText('Status: Reviewed')
  await expect(toast(page).getByRole('button', { name: 'Undo' })).toHaveCount(0)
  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual(
    { p_external_id: ACME.external_id, p_status: 'REVIEW', p_rate: '120 PLN/h B2B', p_notice: '' },
  )
  await page.keyboard.press('Escape')
  await expect(details(page)).toHaveCount(0)
  await expectReviewed(page, 'Senior QA Engineer')
})

test('a status that fails to save rolls back, and Retry saves it', async ({ page }) => {
  let failing = true
  const supabase = await mockSupabase(page, { failRpc: (call) => failing && call.p_status === 'APPLIED' })
  await openAcme(page)
  // Opening it marked it Reviewed.
  await expect.poll(() => supabase.rpcCalls).toEqual([
    { p_external_id: ACME.external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
  ])
  const status = details(page).getByLabel('Status')

  await status.selectOption('APPLIED')
  await expect(toast(page)).toContainText("Couldn't save the status")
  await expect(status).toHaveValue('REVIEW')
  expect(supabase.failedRpcCalls).toHaveLength(1)
  expect(supabase.rpcCalls).toHaveLength(1)

  failing = false
  await toast(page).getByRole('button', { name: 'Retry' }).click()
  await expect(status).toHaveValue('APPLIED')
  await expect(toast(page)).toContainText('Status: Applied')
  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual(
    { p_external_id: ACME.external_id, p_status: 'APPLIED', p_rate: '', p_notice: '' },
  )
})

test('Save, then a status change at once: the last write keeps the new rate', async ({ page }) => {
  // Every write takes a while, so the status change queues behind the Save.
  const supabase = await mockSupabase(page, { rpcDelay: 400 })
  await openAcme(page)
  const view = details(page)

  // Collapsed while there is nothing to note and the offer isn't ready to apply.
  const toggle = view.getByRole('button', { name: 'Your application' })
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await toggle.click()
  await view.getByLabel('Rate you quoted').fill('150 PLN/h B2B')
  await view.getByRole('button', { name: 'Save' }).click()
  await view.getByLabel('Status').selectOption('INTERESTED')

  await expect(view.getByRole('status')).toHaveText('Saved.')
  await expect.poll(() => supabase.rpcCalls).toEqual([
    { p_external_id: ACME.external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
    { p_external_id: ACME.external_id, p_status: 'REVIEW', p_rate: '150 PLN/h B2B', p_notice: '' },
    { p_external_id: ACME.external_id, p_status: 'INTERESTED', p_rate: '150 PLN/h B2B', p_notice: '' },
  ])
  // The Save landing first didn't put the old status back.
  await expect(view.getByLabel('Status')).toHaveValue('INTERESTED')
  await expect(view.getByRole('button', { name: 'Save' })).toBeDisabled()
})

test('the tab title counts the new offers still to review', async ({ page }) => {
  await mockSupabase(page)
  await page.goto('./')
  await expect(page).toHaveTitle('(2) JOffers')

  await card(page, 'Senior QA Engineer').click()
  // Opening it marked it Reviewed.
  await expect(page).toHaveTitle('(1) JOffers')
  const status = details(page).getByLabel('Status')
  await status.selectOption('TO_REVIEW')
  await expect(page).toHaveTitle('(2) JOffers')
  await status.selectOption('INTERESTED')
  await expect(page).toHaveTitle('(1) JOffers')

  await page.keyboard.press('Escape')
  await expect(details(page)).toHaveCount(0)
  await expect(page).toHaveTitle('(1) JOffers')
  await expect(pill(page, 'Senior QA Engineer')).toHaveText('Interested')
})

// The one status change that moves on (§4.9). Phone: in the action bar; desktop: the header.
test('Not for me moves on to the next offer, and Undo puts the status back', async ({ page }) => {
  const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'REVIEW', applied_rate: '120 PLN/h B2B' }) })
  await openAcme(page)

  await details(page).getByRole('button', { name: 'Not for me' }).click()
  await expect(title(page)).toHaveText('QA Analyst')
  await expect(page).toHaveURL(offerUrl(BETA.external_id))
  await expect(toast(page)).toContainText('Status: Not for me')
  // The confirmed rate rides along; Beta, opened To review, is marked Reviewed as usual.
  await expect.poll(() => supabase.rpcCalls).toHaveLength(2)
  expect(supabase.rpcCalls).toEqual(expect.arrayContaining([
    { p_external_id: ACME.external_id, p_status: 'DISMISSED', p_rate: '120 PLN/h B2B', p_notice: '' },
    { p_external_id: BETA.external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
  ]))
  await expect(pill(page, 'Senior QA Engineer')).toHaveText('Not for me')
  // What was turned down sinks to the end of the list.
  await expect(titles(page)).toHaveText(['QA Analyst', 'Senior QA Engineer'])

  // Undo restores the status and stays on the offer it moved to.
  await toast(page).getByRole('button', { name: 'Undo' }).click()
  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual(
    { p_external_id: ACME.external_id, p_status: 'REVIEW', p_rate: '120 PLN/h B2B', p_notice: '' },
  )
  await expect(pill(page, 'Senior QA Engineer')).toHaveCount(0)
  await expect(titles(page)).toHaveText(['Senior QA Engineer', 'QA Analyst'])
  await expect(title(page)).toHaveText('QA Analyst')

  // The move replaced the history entry: back lands on the list, not the dismissed offer.
  await page.goBack()
  await expect(details(page)).toHaveCount(0)
  await expect(page).not.toHaveURL(/[?&]offer=/)
  await expectReviewed(page, 'Senior QA Engineer')
})

test('Not for me on the last offer closes the details', async ({ page }) => {
  const supabase = await mockSupabase(page)
  await page.goto('./')
  await card(page, 'QA Analyst').click()
  await expect(title(page)).toHaveText('QA Analyst')

  await details(page).getByRole('button', { name: 'Not for me' }).click()
  await expect(details(page)).toHaveCount(0)
  await expect(page).not.toHaveURL(/[?&]offer=/)
  await expect(pill(page, 'QA Analyst')).toHaveText('Not for me')
  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual(
    { p_external_id: BETA.external_id, p_status: 'DISMISSED', p_rate: '', p_notice: '' },
  )
})

test('Not for me that fails to save rolls back', async ({ page }) => {
  const supabase = await mockSupabase(page, { failRpc: (call) => call.p_status === 'DISMISSED' })
  await openAcme(page)

  await details(page).getByRole('button', { name: 'Not for me' }).click()
  await expect(title(page)).toHaveText('QA Analyst')
  await expect(toast(page)).toContainText("Couldn't save the status")
  expect(supabase.failedRpcCalls).toHaveLength(1)
  await page.goBack()
  await expect(details(page)).toHaveCount(0)
  await expectReviewed(page, 'Senior QA Engineer')
  await expect(titles(page)).toHaveText(['Senior QA Engineer', 'QA Analyst'])
})

test('Not for me is off for an offer already sent, button and key', async ({ page }) => {
  const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'APPLIED', applied_at: '2026-10-01T10:00:00Z' }) })
  await openAcme(page)

  await expect(details(page).getByRole('link', { name: 'Open offer' })).toBeVisible()
  await expect(details(page).getByRole('button', { name: 'Not for me' })).toHaveCount(0)
  await title(page).focus()
  await page.keyboard.press('x')
  await expect(title(page)).toHaveText('Senior QA Engineer')
  await expect(details(page).getByLabel('Status')).toHaveValue('APPLIED')
  await expect(toast(page)).toHaveCount(0)
  expect(supabase.rpcCalls).toEqual([])
})

test('x is Not for me on desktop, except while picking a status', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === 'phone', 'a keyboard shortcut')
  const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'REVIEW' }) })
  await openAcme(page)

  await details(page).getByLabel('Status').focus()
  await page.keyboard.press('x')
  await expect(title(page)).toHaveText('Senior QA Engineer')

  await title(page).focus()
  await page.keyboard.press('x')
  await expect(title(page)).toHaveText('QA Analyst')
  await expect(page).toHaveURL(offerUrl(BETA.external_id))
  await expect.poll(() => supabase.rpcCalls).toContainEqual(
    { p_external_id: ACME.external_id, p_status: 'DISMISSED', p_rate: '', p_notice: '' },
  )

  // Already Not for me: no button, and x does nothing.
  await card(page, 'Senior QA Engineer').click()
  await expect(title(page)).toHaveText('Senior QA Engineer')
  await expect(details(page).getByRole('button', { name: 'Not for me' })).toHaveCount(0)
  await page.keyboard.press('x')
  await expect(title(page)).toHaveText('Senior QA Engineer')
})

// The action bar holds Not for me, Applied and Open offer (44 px each) at 360 px.
for (const { locale, labels } of [
  { locale: 'en-US', labels: ['Not for me', 'Applied', 'Open offer'] },
  { locale: 'pl-PL', labels: ['Nie dla mnie', 'Wysłane', 'Otwórz ofertę'] },
]) {
  test.describe(`action bar at 360 px (${locale})`, () => {
    test.use({ locale, viewport: { width: 360, height: 740 } })

    test('fits without overflow', async ({ page }, testInfo) => {
      test.skip(testInfo.project.name !== 'phone', 'the phone action bar')
      await mockSupabase(page)
      await page.goto('./')
      await card(page, 'Senior QA Engineer').click()
      const bar = page.locator('.action-bar')
      await expect(bar.locator('.ui-button')).toHaveCount(3)
      for (const [index, label] of labels.entries()) {
        await expect(bar.locator('.ui-button').nth(index)).toContainText(label)
      }
      const boxes = await bar.evaluate((el) => {
        const outer = el.getBoundingClientRect()
        return [...el.children].map((child) => {
          const box = child.getBoundingClientRect()
          // The words themselves, which can stick out of a button that shrank.
          const words = document.createRange()
          words.selectNodeContents(child.querySelector('.ui-button__label')!.firstChild!)
          const text = words.getBoundingClientRect()
          return {
            left: box.left - outer.left, right: outer.right - box.right, width: box.width, height: box.height,
            start: box.left, end: box.right, textStart: text.left, textEnd: text.right,
          }
        })
      })
      expect(boxes).toHaveLength(3)
      for (const [index, box] of boxes.entries()) {
        expect(box.left).toBeGreaterThanOrEqual(0)
        expect(box.right).toBeGreaterThanOrEqual(0)
        expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44)
        expect(box.textStart, `${labels[index]} starts inside its button`).toBeGreaterThanOrEqual(box.start)
        expect(box.textEnd, `${labels[index]} ends inside its button`).toBeLessThanOrEqual(box.end)
        if (index > 0) expect(box.start, 'buttons side by side').toBeGreaterThanOrEqual(boxes[index - 1].end)
      }
    })
  })
}
