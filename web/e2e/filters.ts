import { expect, type Page } from '@playwright/test'

// The filters of the current view (search on phones, published, min score, status, source, work
// mode, sort) live in a sheet behind the bar's Filters button, on every width. Opening an open
// sheet is a no-op.
export const filtersSheet = (page: Page) => page.getByRole('dialog', { name: 'Filters' })

export async function openFilters(page: Page) {
  if (await filtersSheet(page).isVisible()) return
  await page.getByRole('button', { name: /^Filters/ }).click()
  await expect(filtersSheet(page)).toBeVisible()
}

export async function closeFilters(page: Page) {
  await filtersSheet(page).getByRole('button', { name: /^Show \d+ offers?$/ }).click()
  await expect(filtersSheet(page)).toBeHidden()
}

// Search is always in the bar from 1024 px, and in the sheet below that.
export async function search(page: Page, text: string) {
  if ((page.viewportSize()?.width ?? 0) >= 1024) return page.getByRole('searchbox').fill(text)
  await openFilters(page)
  await filtersSheet(page).getByRole('searchbox').fill(text)
  await closeFilters(page)
}

// The four lists. A tab's name carries its count ("New 2"), so match its start.
export const viewTab = (page: Page, name: 'New' | 'CVs' | 'Applied' | 'All') =>
  page.getByRole('radio', { name: new RegExp(`^${name}`) })

// The line under the bar: what the current view holds.
export const statusLine = (page: Page) => page.locator('.batch__summary')
