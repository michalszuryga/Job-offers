import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import { viewTab } from './filters'
import {
  analysed, CV_NAME, gotoLanding, magicLink, mockSupabase, offer, OFFERS, OWNER, signIn,
  type MockOffer, type MockOptions,
} from './supabase-mock'

// From "do I fit?" to an answer: the requirements beside the CV, a CV made for the offer, the
// message to the recruiter, and what came of the application.
const ACME = OFFERS.find((o) => o.title === 'Senior QA Engineer')!
const BETA = OFFERS.find((o) => o.title === 'QA Analyst')!
const DAY = 86_400_000
const daysAgo = (n: number) => new Date(Date.now() - n * DAY).toISOString()

const details = (page: Page) => page.getByRole('complementary', { name: 'Offer details' })
const title = (page: Page) => details(page).getByRole('heading', { level: 2 })
const card = (page: Page, name: string) => page.locator('.offer', { hasText: name })
const toast = (page: Page) => page.locator('.ui-toast')
const makeCv = (page: Page) => details(page).getByRole('button', { name: 'Make a CV' })
const inQueue = (page: Page) => details(page).getByText('In the queue. You get an e-mail when the PDF is ready', { exact: false })

// The database as it stands, with Acme changed. The copy is the test's own, to change further.
const withAcme = (change: object): MockOffer[] => OFFERS.map((o) => (o === ACME ? { ...o, ...change } : { ...o }))
const markLink = (id: string, mark: string) => `./?offer=${encodeURIComponent(id)}&mark=${mark}`

async function openOffer(page: Page, name: string) {
  await card(page, name).click()
  await expect(title(page)).toHaveText(name)
}

// The phone's details cover the list and its tabs.
async function closeDetails(page: Page) {
  await page.keyboard.press('Escape')
  await expect(details(page)).toHaveCount(0)
}

const isDetails = (url: string | URL) => /\/rest\/v1\/jobs\?.*external_id=eq\./.test(String(url))

// Back in the tab after a while, which refreshes the list. The button for it is out of reach on
// a phone while an offer is open.
async function comeBack(page: Page) {
  await page.evaluate(() => {
    const now = Date.now()
    Date.now = () => now + 11 * 60_000
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

const REQUIREMENTS: Parameters<typeof analysed>[1] = [
  ['API testing', 'yes', true], ['SQL', 'yes'], ['Contract tests', 'partial', true],
  ['Playwright', 'yes', true], ['Cypress', 'no', true], ['Jira', 'yes'],
]

test.describe('signed in', () => {
  test.beforeEach(async ({ page }) => {
    await signIn(page)
  })

  test('the fit card counts what you meet and lists what is missing first', async ({ page }) => {
    await mockSupabase(page, {
      offers: withAcme(analysed('medium', REQUIREMENTS, { nice: ['healthcare', 'AI tools'], same_as: 'QA Engineer — Acme' })),
    })
    await page.goto('./')
    // The row says the same in short, in place of the score.
    await expect(card(page, 'Senior QA Engineer')).toContainText('4/6')
    await expect(card(page, 'Senior QA Engineer')).not.toContainText('points')
    await openOffer(page, 'Senior QA Engineer')

    const heading = details(page).getByRole('heading', { name: 'You meet 4 of 6 requirements' })
    await expect(heading).toBeVisible()
    await expect(heading).toContainText('Partial fit')
    await expect(details(page).locator('.fit').getByRole('listitem')).toHaveText([
      'Missing: Cypress · must-have',
      'Partly met: Contract tests · must-have',
      'Met: API testing',
      'Met: SQL',
      'Met: Playwright',
      'Met: Jira',
    ])
    await expect(details(page).getByText('Nice to have for this offer: healthcare, AI tools')).toBeVisible()
    await expect(details(page).getByText('Looks like one you already applied to: QA Engineer — Acme')).toBeVisible()
    await expect(details(page).getByText('Check before applying')).toHaveCount(0)
  })

  for (const [verdict, label] of [['strong', 'Good fit'], ['weak', 'Weak fit']] as const) {
    test(`the verdict badge says ${label}`, async ({ page }) => {
      await mockSupabase(page, { offers: withAcme(analysed(verdict, [['SQL', 'yes'], ['Tosca', 'no']])) })
      await page.goto('./')
      await openOffer(page, 'Senior QA Engineer')
      await expect(details(page).getByRole('heading', { name: 'You meet 1 of 2 requirements' })).toContainText(label)
    })
  }

  test('reasons against come first, once each, with the words of the offer', async ({ page }) => {
    await mockSupabase(page, {
      offers: withAcme({
        // The analysis names the same language the text search found.
        ...analysed('weak', [['SQL', 'yes'], ['German C1', 'no', true]], { blocker: 'wymagany niemiecki' }),
        blockers: JSON.stringify([
          ['wymagany niemiecki', 'Fließende Deutschkenntnisse (C1)'],
          ['stawka do ok. 95 zł/h', ''],
        ]),
      }),
    })
    await page.goto('./')
    await expect(card(page, 'Senior QA Engineer')).toContainText('Needs another language · Rate below your minimum')
    await openOffer(page, 'Senior QA Engineer')

    const fit = details(page).locator('.fit')
    await expect(fit.getByRole('heading')).toHaveText(['Check before applying', /^You meet 1 of 2 requirements/])
    const reasons = fit.getByRole('list').first().getByRole('listitem')
    await expect(reasons).toHaveCount(2)
    await expect(reasons.nth(0).locator('strong')).toHaveText('Needs another language')
    await expect(reasons.nth(0).locator('q')).toHaveText('Fließende Deutschkenntnisse (C1)')
    // A low rate shows in the numbers, so there is nothing to quote.
    await expect(reasons.nth(1)).toHaveText('Rate below your minimum')
    await expect(reasons.nth(1).locator('q')).toHaveCount(0)
  })

  test('an offer nothing is known about has no fit card', async ({ page }) => {
    await mockSupabase(page)
    await page.goto('./')
    await expect(card(page, 'Senior QA Engineer')).toContainText('75 points')
    await openOffer(page, 'Senior QA Engineer')
    // The details have loaded, so the card isn't merely late.
    await expect(details(page).getByText('Full description of Senior QA Engineer.', { exact: false })).toBeVisible()
    await expect(details(page).locator('.fit')).toHaveCount(0)
  })

  test('asking for a CV records it once, says so, and puts the offer in the CVs view', async ({ page }) => {
    const supabase = await mockSupabase(page)
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')

    await makeCv(page).click()
    await expect(inQueue(page)).toBeVisible()
    // In place of the button that was pressed, so the keyboard stays here.
    await expect(inQueue(page)).toBeFocused()
    await expect(makeCv(page)).toHaveCount(0)
    await expect(toast(page)).toContainText('CV in the queue. You get an e-mail when it is ready.')
    expect(supabase.cvRequests).toEqual([ACME.external_id])

    await closeDetails(page)
    await expect(card(page, 'Senior QA Engineer')).toContainText('CV in the queue')
    await viewTab(page, 'CVs').check()
    await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer'])
    await expect(page.locator('.batch__summary')).toHaveText('0 ready · 1 in the queue')
    expect(supabase.cvRequests).toEqual([ACME.external_id])
  })

  test('a request that fails puts the button back, and Retry asks again', async ({ page }) => {
    const options: MockOptions = { failCvRequest: true }
    const supabase = await mockSupabase(page, options)
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')

    await makeCv(page).click()
    await expect(toast(page)).toContainText("Couldn't ask for the CV")
    await expect(makeCv(page)).toBeFocused()
    await expect(inQueue(page)).toHaveCount(0)
    expect(supabase.cvRequests).toEqual([])

    options.failCvRequest = false
    await toast(page).getByRole('button', { name: 'Retry' }).click()
    await expect(inQueue(page)).toBeVisible()
    await expect(toast(page)).toContainText('CV in the queue.')
    expect(supabase.cvRequests).toEqual([ACME.external_id])
  })

  test('a CV that could not be made says why and can be asked for again', async ({ page }) => {
    const supabase = await mockSupabase(page, {
      offers: withAcme({ cv_state: 'failed', ...analysed('strong', [['SQL', 'yes']], { cv_error: 'The CV ran to three pages.' }) }),
    })
    await page.goto('./')
    await expect(card(page, 'Senior QA Engineer')).toContainText('CV failed')
    await openOffer(page, 'Senior QA Engineer')

    await expect(details(page).getByText("The CV couldn't be made. The CV ran to three pages.")).toBeVisible()
    await details(page).getByRole('button', { name: 'Try again' }).click()
    await expect(inQueue(page)).toBeVisible()
    await expect.poll(() => supabase.cvRequests).toEqual([ACME.external_id])
  })

  test('a ready CV saves as a PDF under its name on desktop', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'a phone gets the share sheet')
    await mockSupabase(page, { offers: withAcme({ cv_state: 'ready' }) })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    await expect(details(page).getByText('Ready to send')).toBeVisible()

    const downloading = page.waitForEvent('download')
    await details(page).getByRole('button', { name: 'Save the PDF' }).click()
    const download = await downloading
    expect(download.suggestedFilename()).toBe(CV_NAME)
    expect(await readFile(await download.path(), 'utf8')).toBe('%PDF-1.4 stand-in')
  })

  test('a CV with new sentences asks to read them before it goes out', async ({ page }) => {
    await mockSupabase(page, { offers: withAcme({ cv_state: 'ready' }), cvSentences: ['Profil: „Tests APIs in Postman.”'] })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    await expect(details(page).getByText('Ready. Read the new sentences below before you send it.')).toBeVisible()
    await expect(details(page).getByText('Ready to send')).toHaveCount(0)
    await details(page).getByText('What changed in it').click()
    await expect(details(page).getByText('Profil: „Tests APIs in Postman.”')).toBeVisible()
  })

  test('on a phone a ready CV goes to the share sheet under its name', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'phone', 'desktop downloads the file')
    // The system's sheet can't open here: this one notes what it was handed.
    await page.addInitScript(() => {
      const shared: object[] = []
      Object.assign(window, { shared })
      navigator.canShare = (data) => Boolean(data?.files?.length)
      navigator.share = async (data) => {
        for (const file of data?.files ?? []) shared.push({ name: file.name, type: file.type, text: await file.text() })
      }
    })
    await mockSupabase(page, { offers: withAcme({ cv_state: 'ready' }) })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')

    await details(page).getByRole('button', { name: 'Save the PDF' }).click()
    await expect.poll(() => page.evaluate(() => (window as unknown as { shared: object[] }).shared)).toEqual([
      { name: CV_NAME, type: 'application/pdf', text: '%PDF-1.4 stand-in' },
    ])
  })

  test('the notes of a ready CV open, and it can be made again', async ({ page }) => {
    const supabase = await mockSupabase(page, { offers: withAcme({ cv_state: 'ready' }) })
    await page.goto('./')
    await expect(viewTab(page, 'CVs')).toHaveAccessibleName('CVs 1')
    await openOffer(page, 'Senior QA Engineer')

    const change = details(page).getByText('Profil zaczyna się od testów API')
    const summary = details(page).getByText('What changed in it')
    await expect(summary).toBeVisible()
    await expect(change).toBeHidden()
    await summary.click()
    await expect(change).toBeVisible()
    await expect(details(page).locator('.cv').getByRole('heading', { level: 4 })).toHaveText([
      'Nowe zdania, przeczytaj przed wysłaniem', 'Zmiany', 'Braki względem oferty', 'Kontrola',
    ])

    await details(page).getByRole('button', { name: 'Make it again' }).click()
    await expect(inQueue(page)).toBeVisible()
    await expect.poll(() => supabase.cvRequests).toEqual([ACME.external_id])
  })

  test('a ready CV that fails to load says so, and Try again loads it', async ({ page }) => {
    await mockSupabase(page, { offers: withAcme({ cv_state: 'ready' }) })
    // Registered last, so it answers before the mock. A 500, as postgrest-js retries a 503 itself.
    const FILES = '**/rest/v1/offer_cvs**'
    await page.route(FILES, (route) => route.fulfill({ status: 500, contentType: 'application/json', body: '{"message":"offline"}' }))
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')

    await expect(details(page).getByText("Couldn't load the CV. Check your connection.")).toBeVisible()
    await expect(details(page).getByRole('button', { name: 'Save the PDF' })).toHaveCount(0)
    await page.unroute(FILES)
    await details(page).getByRole('button', { name: 'Try again' }).click()
    const save = details(page).getByRole('button', { name: 'Save the PDF' })
    await expect(save).not.toHaveAttribute('aria-disabled')
    await expect(save).toBeFocused()
  })

  test('a CV made again on another device is the one that saves here', async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'a phone gets the share sheet')
    const options: MockOptions = { offers: withAcme({ cv_state: 'ready' }) }
    await mockSupabase(page, options)
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    const save = details(page).getByRole('button', { name: 'Save the PDF' })
    await expect(save).not.toHaveAttribute('aria-disabled')

    // The list says ready before and after.
    options.cvText = '%PDF-1.4 made again'
    const read = page.waitForResponse('**/rest/v1/offer_cvs**')
    await comeBack(page)
    await read
    await expect(save).not.toHaveAttribute('aria-disabled')
    const downloading = page.waitForEvent('download')
    await save.click()
    expect(await readFile(await (await downloading).path(), 'utf8')).toBe('%PDF-1.4 made again')
  })

  for (const first of ['Not for me', 'Make a CV']) {
    test(`Not for me and Make a CV are saved in the order they were chosen: ${first} first`, async ({ page }) => {
      await mockSupabase(page, { offers: withAcme({ application_status: 'REVIEW' }) })
      const saved: string[] = []
      let calls = 0
      await page.route('**/rest/v1/rpc/*', async (route) => {
        calls += 1
        // Only the first is slow, so the second would overtake it if it didn't wait.
        if (calls === 1) await new Promise((resolve) => setTimeout(resolve, 800))
        saved.push(route.request().postDataJSON().p_status ?? 'CV')
        await route.fallback()
      })
      await page.goto('./')
      await openOffer(page, 'Senior QA Engineer')
      const status = details(page).getByLabel('Status')
      const steps = [() => status.selectOption('DISMISSED'), () => makeCv(page).click()]
      const inOrder = first === 'Not for me'
      for (const step of inOrder ? steps : steps.toReversed()) await step()

      await expect(status).toHaveValue(inOrder ? 'REVIEW' : 'DISMISSED')
      await expect.poll(() => saved).toEqual(inOrder ? ['DISMISSED', 'CV'] : ['CV', 'DISMISSED'])
      await expect(status).toHaveValue(inOrder ? 'REVIEW' : 'DISMISSED')
    })
  }

  test("the e-mail's CV link asks once, and not again on reload, Back or Forward", async ({ page }) => {
    const offers = withAcme({})
    const supabase = await mockSupabase(page, { offers })
    await page.goto('./')
    await expect(card(page, 'Senior QA Engineer')).toBeVisible()
    await page.goto(markLink(ACME.external_id, 'cv'))

    await expect(title(page)).toHaveText('Senior QA Engineer')
    await expect(inQueue(page)).toBeVisible()
    await expect(toast(page)).toContainText('CV in the queue.')
    expect(supabase.cvRequests).toEqual([ACME.external_id])
    await expect(page).not.toHaveURL(/mark=/)
    await expect(page).toHaveURL(new RegExp(`[?&]offer=${encodeURIComponent(ACME.external_id)}$`))
    // Opened, so Reviewed, as when it is opened from the list.
    await expect.poll(() => supabase.rpcCalls).toEqual([
      { p_external_id: ACME.external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
    ])

    // What the database holds from here on.
    Object.assign(offers.find((o) => o.external_id === ACME.external_id)!, { cv_state: 'requested', application_status: 'REVIEW' })
    await page.reload()
    await expect(inQueue(page)).toBeVisible()
    await page.goBack()
    await expect(details(page)).toHaveCount(0)
    await expect(card(page, 'Senior QA Engineer')).toBeVisible()
    await page.goForward()
    await expect(inQueue(page)).toBeVisible()
    expect(supabase.cvRequests).toEqual([ACME.external_id])
  })

  test("the e-mail's CV link leaves the status of an offer already past Reviewed alone", async ({ page }) => {
    const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'INTERESTED' }) })
    await page.goto(markLink(ACME.external_id, 'cv'))

    await expect(inQueue(page)).toBeVisible()
    await expect(toast(page)).toContainText('CV in the queue.')
    expect(supabase.cvRequests).toEqual([ACME.external_id])
    await expect(details(page).getByLabel('Status')).toHaveValue('INTERESTED')
    expect(supabase.rpcCalls).toEqual([])
  })

  test("the e-mail's CV link never takes an application out of Applied", async ({ page }) => {
    const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'APPLIED', applied_at: daysAgo(3) }) })
    await page.goto(markLink(ACME.external_id, 'cv'))

    await expect(title(page)).toHaveText('Senior QA Engineer')
    await expect(page).not.toHaveURL(/mark=/)
    await expect(details(page).getByLabel('Status')).toHaveValue('APPLIED')
    expect(supabase.rpcCalls).toEqual([])
    // Nor makes one for an application already sent.
    expect(supabase.cvRequests).toEqual([])
  })

  test("the e-mail's CV link asks again where Not for me had called the CV off", async ({ page }) => {
    const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'DISMISSED', cv_state: 'requested' }) })
    await page.goto(markLink(ACME.external_id, 'cv'))

    await expect(inQueue(page)).toBeVisible()
    await expect(toast(page)).toContainText('CV in the queue.')
    await expect(details(page).getByLabel('Status')).toHaveValue('REVIEW')
    expect(supabase.cvRequests).toEqual([ACME.external_id])
  })

  test("an e-mail link to an offer that is gone does nothing to the next one opened", async ({ page }) => {
    const supabase = await mockSupabase(page)
    await page.goto(markLink('https://board.test/gone', 'cv'))
    await openOffer(page, 'QA Analyst')

    // Opening it is all that happened to it.
    await expect.poll(() => supabase.rpcCalls).toEqual([
      { p_external_id: BETA.external_id, p_status: 'REVIEW', p_rate: '', p_notice: '' },
    ])
    await expect(makeCv(page)).toBeVisible()
    expect(supabase.cvRequests).toEqual([])
  })

  for (const cv_state of ['ready', 'requested']) {
    test(`the e-mail's CV link only opens an offer whose CV is ${cv_state}`, async ({ page }) => {
      const supabase = await mockSupabase(page, { offers: withAcme({ cv_state }) })
      await page.goto(markLink(ACME.external_id, 'cv'))
      await expect(cv_state === 'ready' ? details(page).getByText('Ready to send') : inQueue(page)).toBeVisible()
      await expect(page).not.toHaveURL(/mark=/)
      await expect.poll(() => supabase.rpcCalls).toEqual([expect.objectContaining({ p_status: 'REVIEW' })])
      expect(supabase.cvRequests).toEqual([])
    })
  }

  test('asking for a CV takes an offer back from Not for me, from the link and from the details', async ({ page }) => {
    const options: MockOptions = { offers: withAcme({ application_status: 'DISMISSED' }), failCvRequest: true }
    const supabase = await mockSupabase(page, options)
    const status = details(page).getByLabel('Status')
    await page.goto(markLink(ACME.external_id, 'cv'))

    // Not saved, so both are as they were.
    await expect(toast(page)).toContainText("Couldn't ask for the CV")
    await expect(status).toHaveValue('DISMISSED')
    options.failCvRequest = false
    await makeCv(page).click()
    await expect(inQueue(page)).toBeVisible()
    await expect(status).toHaveValue('REVIEW')
    await expect.poll(() => supabase.cvRequests).toEqual([ACME.external_id])
    // request_cv changes the status itself.
    expect(supabase.rpcCalls).toEqual([])
  })

  for (const retried of [false, true]) {
    test(`after Make it again${retried ? ' and a Retry' : ''}, the earlier PDF is not offered as the new one`, async ({ page }) => {
      const options: MockOptions = { offers: withAcme({ cv_state: 'ready' }), failCvRequest: retried }
      await mockSupabase(page, options)
      await page.goto('./')
      await openOffer(page, 'Senior QA Engineer')
      const save = details(page).getByRole('button', { name: 'Save the PDF' })
      await expect(save).not.toHaveAttribute('aria-disabled')
      await details(page).getByText('What changed in it').click()
      await details(page).getByRole('button', { name: 'Make it again' }).click()
      if (retried) {
        await expect(toast(page)).toContainText("Couldn't ask for the CV")
        // Not replaced after all.
        await expect(save).not.toHaveAttribute('aria-disabled')
        await expect(save).toBeFocused()
        options.failCvRequest = false
        await toast(page).getByRole('button', { name: 'Retry' }).click()
        await expect(inQueue(page)).toBeVisible()
      } else {
        await expect(inQueue(page)).toBeFocused()
      }

      // Made: the list says so at once, while the new file is still on its way.
      let release = () => {}
      const held = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route('**/rest/v1/offer_cvs**', async (route) => {
        await held
        await route.fallback()
      })
      await comeBack(page)
      await expect(save).toHaveAttribute('aria-disabled', 'true')
      release()
      await expect(save).not.toHaveAttribute('aria-disabled')
    })
  }

  test('a CV that is ready after a failed remake says it is the earlier one', async ({ page }) => {
    await mockSupabase(page, {
      offers: withAcme({ cv_state: 'ready', ...analysed('strong', [['SQL', 'yes']], { cv_error: 'The CV ran to three pages.' }) }),
    })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    const failed = details(page).getByText('Making it again failed: The CV ran to three pages. This is the earlier CV.')
    await expect(failed).toBeVisible()
    await expect(details(page).getByRole('button', { name: 'Save the PDF' })).toBeVisible()

    // Made at last. That there is no reason any more is in the details, which can't be read now.
    await details(page).getByText('What changed in it').click()
    await details(page).getByRole('button', { name: 'Make it again' }).click()
    await expect(inQueue(page)).toBeVisible()
    await page.route(isDetails, (route) => route.fulfill({ status: 500, contentType: 'application/json', body: '{"message":"offline"}' }))
    const read = page.waitForResponse((response) => isDetails(response.url()))
    await comeBack(page)
    await read
    await expect(details(page).getByText('Ready to send')).toBeVisible()
    await expect(failed).toHaveCount(0)
  })

  test('the open offer shows what a refresh brings, and keeps it when a later one fails', async ({ page }) => {
    const offers = withAcme({ application_status: 'REVIEW', cv_state: 'requested' })
    await mockSupabase(page, { offers })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    await expect(details(page).getByText('Full description of Senior QA Engineer.', { exact: false })).toBeVisible()
    await expect(details(page).locator('.fit')).toHaveCount(0)

    const acme = offers.find((o) => o.external_id === ACME.external_id)!
    Object.assign(acme, {
      cv_state: 'failed',
      ...analysed('medium', [['SQL', 'yes'], ['Cypress', 'no']], { message: 'Hi, I test APIs.', cv_error: 'No Chrome.' }),
    })
    await comeBack(page)
    await expect(details(page).locator('.fit').getByRole('listitem')).toHaveText(['Missing: Cypress', 'Met: SQL'])
    await expect(details(page).getByText('Hi, I test APIs.')).toBeVisible()
    await expect(details(page).getByText("The CV couldn't be made. No Chrome.")).toBeVisible()

    // The next analysis can't be read: what is on screen stays.
    const failed = page.waitForResponse((response) => isDetails(response.url()) && response.status() === 500)
    await page.route(isDetails, (route) => route.fulfill({ status: 500, contentType: 'application/json', body: '{"message":"offline"}' }))
    Object.assign(acme, { cv_state: 'ready' })
    await comeBack(page)
    await failed
    await expect(details(page).getByText('Ready to send')).toBeVisible()
    await expect(details(page).locator('.fit').getByRole('listitem')).toHaveCount(2)
    await expect(details(page).getByText("Couldn't load the details", { exact: false })).toHaveCount(0)
  })

  test('a draft with names your facts lack warns above the text, and a refused copy says so', async ({ page }) => {
    await page.addInitScript(() => {
      navigator.clipboard.writeText = () => Promise.reject(new DOMException('denied', 'NotAllowedError'))
    })
    const errors: Error[] = []
    page.on('pageerror', (error) => errors.push(error))
    await mockSupabase(page, {
      offers: withAcme(analysed('strong', [['SQL', 'yes']], { message: 'Hi, I use Selenium.', message_check: ['Selenium', 'Tosca'] })),
    })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')

    await expect(details(page).locator('.message p')).toHaveText([
      "Check before sending. Your facts don't mention: Selenium, Tosca.",
      'Hi, I use Selenium.',
    ])
    await details(page).getByRole('button', { name: 'Copy' }).click()
    await expect(toast(page)).toContainText("Couldn't copy. Select the text instead.")
    expect(errors).toEqual([])
  })

  test('the message to the recruiter can be copied', async ({ page, context }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write'])
    const message = 'Hi, I test APIs in Postman and data in SQL every day. — „QA”'
    await mockSupabase(page, { offers: withAcme(analysed('strong', [['SQL', 'yes']], { message })) })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')

    await expect(details(page).getByRole('heading', { name: 'Message to the recruiter' })).toBeVisible()
    await expect(details(page).getByText(message)).toBeVisible()
    await details(page).getByRole('button', { name: 'Copy' }).click()
    await expect(toast(page)).toContainText('Message copied')
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(message)
  })

  test('Applied, then the answer: Interview, Rejected, and switched off again', async ({ page }) => {
    const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'REVIEW', applied_rate: '120 PLN/h B2B' }) })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    const status = details(page).getByLabel('Status')
    await expect(details(page).getByRole('heading', { name: 'Any answer?' })).toHaveCount(0)
    await expect(makeCv(page)).toBeVisible()

    // One tap, from the action bar (the header on desktop).
    await details(page).getByRole('button', { name: 'Mark as applied' }).click()
    await expect(toast(page)).toContainText('Status: Applied')
    await expect(status).toHaveValue('APPLIED')
    await expect(details(page).getByRole('button', { name: 'Applied', exact: true })).toHaveAttribute('aria-disabled', 'true')
    await expect(details(page).getByRole('button', { name: 'Not for me' })).toHaveCount(0)
    // It is sent, so there is no CV left to make.
    await expect(makeCv(page)).toHaveCount(0)

    await expect(details(page).getByRole('heading', { name: 'Any answer?' })).toBeVisible()
    const interview = details(page).getByRole('button', { name: 'Interview' })
    const rejected = details(page).getByRole('button', { name: 'Rejected' })
    await expect(interview).toHaveAttribute('aria-pressed', 'false')
    await expect(rejected).toHaveAttribute('aria-pressed', 'false')

    await interview.click()
    await expect(interview).toHaveAttribute('aria-pressed', 'true')
    await expect(status).toHaveValue('INTERVIEW')
    await rejected.click()
    await expect(rejected).toHaveAttribute('aria-pressed', 'true')
    await expect(interview).toHaveAttribute('aria-pressed', 'false')
    await expect(status).toHaveValue('REJECTED')
    await rejected.click()
    await expect(rejected).toHaveAttribute('aria-pressed', 'false')
    await expect(interview).toHaveAttribute('aria-pressed', 'false')
    await expect(status).toHaveValue('APPLIED')

    // Each saved at once, with the rate noted before.
    await expect.poll(() => supabase.rpcCalls).toEqual(
      ['APPLIED', 'INTERVIEW', 'REJECTED', 'APPLIED'].map((p_status) => ({
        p_external_id: ACME.external_id, p_status, p_rate: '120 PLN/h B2B', p_notice: '',
      })),
    )
  })

  test('the Applied view lists the newest application first, whatever the score or the answer', async ({ page }) => {
    const sent = (id: string, name: string, score: number, days: number, application_status = 'APPLIED') =>
      offer(id, name, `${name} Co`, score, 400, { application_status, applied_at: daysAgo(days) })
    await mockSupabase(page, {
      offers: [
        sent('old', 'Oldest', 95, 20, 'INTERVIEW'), sent('mid', 'Middle', 80, 9), ...OFFERS,
        sent('last', 'Latest', 20, 1), sent('no', 'Turned down', 10, 12, 'REJECTED'),
      ],
    })
    await page.goto('./')
    await viewTab(page, 'Applied').check()

    await expect(page.locator('.offer-title')).toHaveText(['Latest', 'Middle', 'Turned down', 'Oldest'])
    // How long ago it was sent, not published; and no match once it is.
    await expect(page.locator('.offer__age')).toHaveText(['24 h', '9 d', '12 d', '20 d'])
    await expect(page.locator('.offer__match')).toHaveCount(0)
    await expect(page.locator('.batch__summary')).toHaveText('2 answered · 1 quiet for over a week')
  })

  test('an offer just marked as applied is the first in the Applied view', async ({ page }) => {
    await mockSupabase(page, {
      offers: [...OFFERS, offer('before', 'Sent before', 'Before Co', 50, 400, { application_status: 'APPLIED', applied_at: daysAgo(3) })],
    })
    await page.goto('./')
    await openOffer(page, 'Senior QA Engineer')
    await details(page).getByRole('button', { name: 'Mark as applied' }).click()
    await expect(toast(page)).toContainText('Status: Applied')
    await closeDetails(page)

    await viewTab(page, 'Applied').check()
    await expect(page.locator('.offer-title')).toHaveText(['Senior QA Engineer', 'Sent before'])
    await expect(card(page, 'Senior QA Engineer').locator('.offer__age')).toHaveText('now')
    await openOffer(page, 'Senior QA Engineer')
    await expect(details(page).getByText('Applied just now')).toBeVisible()
  })
})

test.describe('signed out', () => {
  test("the e-mail's CV link asks once after signing in with the code", async ({ page }) => {
    const supabase = await mockSupabase(page)
    await gotoLanding(page, markLink(ACME.external_id, 'cv'))
    await page.getByLabel('Email').fill(OWNER.email)
    await page.getByRole('button', { name: 'Have a code? Enter it' }).click()
    await page.getByLabel('6-digit code').fill('123456')
    expect(supabase.cvRequests).toEqual([])
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()

    await expect(title(page)).toHaveText('Senior QA Engineer')
    await expect(inQueue(page)).toBeVisible()
    await expect(toast(page)).toContainText('CV in the queue.')
    await expect(page).not.toHaveURL(/mark=/)

    await page.reload()
    await expect(title(page)).toHaveText('Senior QA Engineer')
    expect(supabase.cvRequests).toEqual([ACME.external_id])
  })

  test("the e-mail's CV link asks once after signing in with the link", async ({ page }) => {
    const supabase = await mockSupabase(page)
    await gotoLanding(page, markLink(ACME.external_id, 'cv'))
    await page.getByLabel('Email').fill(OWNER.email)
    await page.getByRole('button', { name: 'Send sign-in link' }).click()
    await expect(page.getByRole('status')).toContainText(`sent a sign-in link to ${OWNER.email}`)

    // The link opens a page of its own, in the same browser.
    await page.goto('about:blank')
    const before = await page.evaluate(() => history.length)
    await page.goto(magicLink(String(supabase.otpRequests[0].redirect_to)))
    await expect(card(page, 'QA Analyst')).toBeAttached()
    await expect(title(page)).toHaveText('Senior QA Engineer')
    await expect(inQueue(page)).toBeVisible()
    await expect(toast(page)).toContainText('CV in the queue.')
    expect(supabase.cvRequests).toEqual([ACME.external_id])

    // Nothing of the sign-in stays in the address, nor in an entry of its own to go back to.
    await expect(page).toHaveURL(new RegExp(`[?&]offer=${encodeURIComponent(ACME.external_id)}$`))
    expect(await page.evaluate(() => history.length)).toBe(before + 1)
  })

  test('a sign-in link opened again does not repeat the mark it carried', async ({ page }) => {
    const supabase = await mockSupabase(page, { offers: withAcme({ application_status: 'INTERVIEW' }) })
    await signIn(page)
    // Used links come back with the reason in the fragment.
    await page.goto(`${markLink(ACME.external_id, 'applied')}#error=access_denied&error_code=otp_expired`)
    await expect(title(page)).toHaveText('Senior QA Engineer')
    await expect(details(page).getByLabel('Status')).toHaveValue('INTERVIEW')
    await expect(page).toHaveURL(new RegExp(`[?&]offer=${encodeURIComponent(ACME.external_id)}$`))
    expect(supabase.rpcCalls).toEqual([])
  })
})
