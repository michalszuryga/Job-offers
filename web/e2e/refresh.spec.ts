import { expect, test, type Page } from '@playwright/test'
import { mockSupabase, OFFERS, signIn, type MockOptions } from './supabase-mock'

// A refresh reads the database while the owner goes on working: what they changed stays.
const ACME = OFFERS.find((o) => o.title === 'Senior QA Engineer')!

const details = (page: Page) => page.getByRole('complementary', { name: 'Offer details' })
const isList = (url: URL) => url.pathname === '/rest/v1/jobs' && !url.searchParams.has('external_id')

// Back in the tab after a while, which refreshes the list (on a phone the button is out of reach
// while an offer is open).
const comeBack = (page: Page, minutes = 11) =>
  page.evaluate((away) => {
    const now = Date.now()
    Date.now = () => now + away * 60_000
    document.dispatchEvent(new Event('visibilitychange'))
  }, minutes)

test.beforeEach(async ({ page }) => {
  await signIn(page)
})

test('what is changed while a refresh runs survives it, and is what the next save builds on', async ({ page }) => {
  const supabase = await mockSupabase(page)
  await page.goto('./')
  await page.locator('.offer', { hasText: 'Senior QA Engineer' }).click()
  await expect.poll(() => supabase.rpcCalls.length).toBe(1)

  // Holds the list as it was read before any of the changes below.
  let release = () => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(isList, async (route) => {
    await held
    await route.fallback()
  })
  const asked = page.waitForRequest((request) => isList(new URL(request.url())))
  await comeBack(page)
  await asked

  await details(page).getByRole('button', { name: 'Make a CV' }).click()
  await expect(page.locator('.ui-toast')).toContainText('CV in the queue.')
  await details(page).getByLabel('Status').selectOption('INTERESTED')
  await expect.poll(() => supabase.rpcCalls.at(-1)).toMatchObject({ p_status: 'INTERESTED' })
  const landed = page.waitForResponse((response) => isList(new URL(response.url())))
  release()
  await landed
  // The refresh is over once its button is idle again.
  await expect(page.locator('.batch__refresh')).not.toHaveAttribute('aria-busy')

  await expect(details(page).getByText('In the queue.', { exact: false })).toBeVisible()
  await expect(details(page).getByLabel('Status')).toHaveValue('INTERESTED')
  const rate = details(page).getByLabel('Rate you quoted')
  if (!(await rate.isVisible())) await details(page).getByText('Your application').click()
  await rate.fill('150')
  await details(page).getByRole('button', { name: 'Save', exact: true }).click()
  await expect.poll(() => supabase.rpcCalls.at(-1)).toEqual({
    p_external_id: ACME.external_id, p_status: 'INTERESTED', p_rate: '150', p_notice: '',
  })
})

test('a refresh that overtakes a slow save does not undo it', async ({ page }) => {
  const options = { rpcDelay: 0 }
  const supabase = await mockSupabase(page, options)
  await page.goto('./')
  await page.locator('.offer', { hasText: 'Senior QA Engineer' }).click()
  await expect.poll(() => supabase.rpcCalls.length).toBe(1)

  options.rpcDelay = 2_000
  await details(page).getByRole('button', { name: 'Mark as applied' }).click()
  // Starts after the change and ends before it is saved.
  const landed = page.waitForResponse((response) => isList(new URL(response.url())))
  await comeBack(page)
  await landed
  await expect(page.locator('.batch__refresh')).not.toHaveAttribute('aria-busy')
  expect(supabase.rpcCalls).toHaveLength(1)
  await expect(details(page).getByLabel('Status')).toHaveValue('APPLIED')
  await expect(details(page).getByText(/^Applied (just now|\d+ min ago)$/)).toBeVisible()
  await expect.poll(() => supabase.rpcCalls.at(-1)).toMatchObject({ p_status: 'APPLIED' })
})

test('a refresh during a save still brings what else is new about that offer', async ({ page }) => {
  const offers = OFFERS.map((o) => ({ ...o }))
  const options: MockOptions = { offers }
  const supabase = await mockSupabase(page, options)
  await page.goto('./')
  await page.locator('.offer', { hasText: 'Senior QA Engineer' }).click()
  await details(page).getByRole('button', { name: 'Make a CV' }).click()
  await expect(page.locator('.ui-toast')).toContainText('CV in the queue.')
  expect(supabase.rpcCalls).toHaveLength(1)

  // Saved, and made since. The status is being saved while the list is read again.
  Object.assign(offers.find((o) => o.external_id === ACME.external_id)!, { cv_state: 'ready', application_status: 'REVIEW' })
  options.rpcDelay = 2_000
  await details(page).getByLabel('Status').selectOption('INTERESTED')
  const landed = page.waitForResponse((response) => isList(new URL(response.url())))
  await comeBack(page)
  await landed
  await expect(page.locator('.batch__refresh')).not.toHaveAttribute('aria-busy')
  expect(supabase.rpcCalls).toHaveLength(1)
  await expect(details(page).getByLabel('Status')).toHaveValue('INTERESTED')
  await expect(details(page).getByText('Ready to send')).toBeVisible()
})

// Sooner while a CV is being made; nobody makes one for an offer that is dismissed or already sent.
for (const [status, sooner] of [['REVIEW', true], ['DISMISSED', false], ['APPLIED', false]] as const) {
  test(`after 3 minutes away, a CV asked for on an offer marked ${status} ${sooner ? 'is worth' : 'is no reason for'} a refresh`, async ({ page }) => {
    let reads = 0
    page.on('request', (request) => {
      if (isList(new URL(request.url()))) reads += 1
    })
    await mockSupabase(page, {
      offers: OFFERS.map((o) => (o === ACME ? { ...o, application_status: status, cv_state: 'requested' } : o)),
    })
    await page.goto('./')
    await expect(page.locator('.offer').first()).toBeVisible()
    await comeBack(page, 3)
    // A refresh is asked for in the same breath, or not at all.
    await expect(page.locator('.batch__refresh')).not.toHaveAttribute('aria-busy')
    expect(reads).toBe(sooner ? 2 : 1)
    await comeBack(page, 11)
    await expect.poll(() => reads).toBe(sooner ? 3 : 2)
  })
}
