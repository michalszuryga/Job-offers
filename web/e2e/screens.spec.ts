import { join } from 'node:path'
import { test, type Page, type TestInfo } from '@playwright/test'
import { analysed, mockSupabase, offer, signIn } from './supabase-mock'

// Opt-in (npm run test:screens): writes PNGs to web/screens/ for a human review of the design.
// Nothing is asserted beyond the content having loaded.
const SCREENS = join(import.meta.dirname, '..', 'screens')

// Viewport only: what fits above the fold is what the density review needs (plan §1 #2).
const shooter = (page: Page, testInfo: TestInfo, scheme: string) => (name: string) =>
  page.screenshot({
    path: join(SCREENS, `${testInfo.project.name}-${scheme}-${name}.png`),
    animations: 'disabled',
  })

const DESCRIPTION =
  'Northwind Health is looking for a QA Engineer to join a remote team building a healthcare SaaS '
  + 'platform used by 300 clinics. You will own the test strategy for the patient portal and its public API.'
  + 'Zakres obowiązków • Designing and maintaining end-to-end tests in Playwright and TypeScript • Testing REST '
  + 'APIs with Postman and contract tests • Writing SQL queries to verify data in PostgreSQL • Reviewing pull '
  + 'requests and pairing with developers on testability • Improving CI/CD pipelines in GitHub Actions Wymagania '
  + '• 3+ years of experience in software testing • Strong knowledge of Playwright or Cypress • Experience with '
  + 'API testing and SQL • Fluent English (B2+) Mile widziane • Experience in healthcare or fintech • Familiarity '
  + 'with AI-assisted testing tools Oferujemy • 100% remote work • B2B contract • Private medical care • Budget '
  + 'for conferences and training • Flexible hours'

const DAY = 86_400_000
const daysAgo = (n: number) => new Date(Date.now() - n * DAY).toISOString()

// Every kind of row the list draws, with titles and salaries of real lengths.
const FULL = [
  offer('northwind', 'QA Engineer (Playwright, API)', 'Northwind Health', 60, 5, {
    salary_min: 140, salary_max: 170, salary_currency: 'PLN', salary_period: 'hour', cv_state: 'ready', description: DESCRIPTION,
    ...analysed('strong', [
      ['3+ lata w testowaniu', 'yes', true], ['Playwright albo Cypress', 'yes', true], ['Testy API i SQL', 'yes', true],
      ['Angielski B2+', 'yes', true], ['Testy kontraktowe', 'partial'], ['CI/CD w GitHub Actions', 'no'],
    ], {
      nice: ['doświadczenie w healthcare', 'narzędzia AI w testach'],
      message: 'Hi, I test healthcare software every day: APIs in Postman, end-to-end tests in Playwright and data checks in SQL. '
        + 'I would like to talk about the QA Engineer role on the patient portal.',
    }),
  }),
  offer('tundra', 'Manual Tester with SQL', 'Tundra Bank', 48, 2, {
    source: 'Pracuj.pl', salary_min: 18000, salary_max: 21000, salary_currency: 'PLN', salary_period: 'month',
    ...analysed('medium', [
      ['SQL', 'yes', true], ['Testy manualne', 'yes', true], ['JMeter', 'no', true], ['Jira', 'yes'], ['SOAP', 'partial'],
    ]),
  }),
  offer('halden', 'Senior Software Test Engineer – Embedded Medical Devices', 'Halden Medical Systems', 71, 9, {
    source: 'No Fluff Jobs', blockers: JSON.stringify([['wymagany niemiecki', 'Fließende Deutschkenntnisse (C1)']]),
  }),
  offer('kite', 'QA Specialist', 'Kite Logistics', 44, 14, {
    salary_min: 90, salary_max: 95, salary_currency: 'PLN', salary_period: 'hour',
    blockers: JSON.stringify([['stawka do ok. 95 zł/h', ''], ['dni w biurze', 'hybrid model, 2 days a week in our Kraków office']]),
  }),
  offer('lumen', 'Quality Assurance Engineer', 'Lumen Pay', 55, 20, {
    source: 'Himalayas', salary_min: 45000, salary_max: 60000, salary_currency: 'EUR', salary_period: 'year',
    application_status: 'REVIEW',
  }),
  offer('osprey', 'Test Analyst', 'Osprey Insurance', 39, 22, {
    contract: 'Umowa o pracę', application_status: 'REVIEW', cv_state: 'requested',
    ...analysed('weak', [['Tosca', 'no', true], ['Guidewire', 'no', true], ['Angielski', 'yes']]),
  }),
  offer('raven', 'Tester oprogramowania', 'Raven Soft', 41, 23, {
    source: 'Bulldogjob', application_status: 'DISMISSED',
  }),
  offer('maple', 'QA Engineer – Payments', 'Maple Commerce', 63, 90, {
    application_status: 'APPLIED', applied_at: daysAgo(9), salary_min: 130, salary_max: 150, salary_currency: 'PLN', salary_period: 'hour',
  }),
  offer('cedar', 'API Tester', 'Cedar Labs', 58, 130, { application_status: 'INTERVIEW', applied_at: daysAgo(12) }),
  offer('birch', 'Quality Engineer', 'Birch & Co', 52, 160, { application_status: 'REJECTED', applied_at: daysAgo(20) }),
]
const NEW = FULL.slice(0, 7).map((row) => row.external_id)

const open = async (page: Page) => {
  await mockSupabase(page, { offers: FULL, newIds: NEW })
  await signIn(page)
  await page.goto('./')
  await page.locator('.offer').first().waitFor()
}
const row = (page: Page, title: string) => page.locator('.offer', { hasText: title })
const details = (page: Page) => page.locator('aside.details')
const into = (page: Page, selector: string) =>
  details(page).locator(selector).evaluate((element) => element.scrollIntoView({ block: 'start' }))

for (const scheme of ['light', 'dark'] as const) {
  test.describe(`${scheme} scheme`, { tag: '@screens' }, () => {
    test.use({ colorScheme: scheme, locale: 'pl-PL' })

    test('the views and an analysed offer', async ({ page }, testInfo) => {
      const shot = shooter(page, testInfo, scheme)
      await open(page)
      await shot('list')

      await row(page, 'Playwright, API').click()
      await details(page).getByText('Northwind Health is looking').waitFor()
      await shot('details')
      await into(page, '.cv')
      await shot('details-cv')
      await into(page, '.tracking')
      await shot('details-more')

      await page.goto('./')
      await page.getByRole('radio', { name: /^Wysłane/ }).check()
      await row(page, 'QA Engineer – Payments').waitFor()
      await shot('sent')
      await row(page, 'QA Engineer – Payments').click()
      await details(page).getByText('Full description of').waitFor()
      await shot('sent-details')
    })

    test('an offer with reasons against it, the filters and the shortcuts', async ({ page }, testInfo) => {
      const shot = shooter(page, testInfo, scheme)
      await open(page)
      await page.getByRole('radio', { name: 'Wszystkie' }).check()
      await page.getByRole('button', { name: /^Filtry/ }).click()
      await page.getByRole('dialog', { name: 'Filtry' }).waitFor()
      await shot('filters')
      await page.keyboard.press('Escape')
      if (testInfo.project.name === 'desktop') {
        await page.keyboard.press('?')
        // By name: the filters may still be on their way out.
        await page.getByRole('dialog', { name: 'Skróty klawiszowe' }).waitFor()
        await shot('shortcuts')
        await page.keyboard.press('Escape')
      }
      await row(page, 'QA Specialist').click()
      await details(page).getByText('Full description of').waitFor()
      await shot('details-against')
      await into(page, '.match')
      await shot('details-score')
    })
  })
}
