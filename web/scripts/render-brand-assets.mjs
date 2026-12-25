// Renders the brand assets from brand/mark.svg (plan §2.1, P2): the PNGs and
// favicon in public/, and brand/logo.svg with its wordmark outlined.
// Run from web/ after changing the mark, the palette or the OG copy, then commit them:
//   npm run brand
// Uses the Playwright Chromium the e2e suite already installs, so no image deps.
import { copyFileSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'
import { outlineText } from './outline-text.mjs'

const web = (path) => fileURLToPath(new URL(`../${path}`, import.meta.url))

const MARK = readFileSync(web('brand/mark.svg'), 'utf8')
const FONT = readFileSync(web('node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2'))
const TOKENS = readFileSync(web('src/styles/tokens.css'), 'utf8')

// Colours straight from tokens.css, so the assets follow palette changes.
function token(name) {
  const pair = TOKENS.match(new RegExp(`--${name}:light-dark\\((#\\w+),(#\\w+)\\)`))
  if (!pair) throw new Error(`--${name} is not a light-dark() pair in tokens.css`)
  return { light: pair[1], dark: pair[2] }
}
// og.png is the light palette's poster.
const light = (name) => token(name).light

const [, glyph] = MARK.match(/(<g[\s\S]*<\/g>)/)
// The mark is flat: one fill under the bars and the dot.
const [, markFill] = MARK.match(/<rect[^>]*fill="([^"]+)"/)
// Width of the glyph: the bars from x=7 to the dot's right edge at 26.7.
const GLYPH = 20

// The glyph on a full-bleed square, scaled so the ring spans `ratio` of the side.
// The platform (iOS corners, maskable shapes) crops it, so nothing here is transparent.
function fullBleed(ratio) {
  const side = GLYPH / ratio
  const origin = 16 - side / 2
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${origin} ${origin} ${side} ${side}">`
    + `<rect x="${origin}" y="${origin}" width="${side}" height="${side}" fill="${markFill}"/>${glyph}</svg>`
}

const FONT_FACE = `@font-face{font-family:Inter;font-weight:100 900;src:url(data:font/woff2;base64,${FONT.toString('base64')}) format('woff2')}`

const page = (body, css = '') => `<!doctype html><meta charset="utf-8"><style>
${FONT_FACE}
*{margin:0;box-sizing:border-box}
html,body{width:100%;height:100%;background:transparent}
body>svg{display:block;width:100%;height:100%}
${css}</style>${body}`

// Three lines of the board: age, offer, rate, requirements met. Made-up companies, as in the demo.
const ROWS = [
  ['3 h', 'QA Engineer, API', 'Northbeam Health', '140–170 PLN/h', '8/9'],
  ['5 h', 'Senior Test Engineer', 'Kestrel Cloud', '150–180 PLN/h', '7/8'],
  ['9 h', 'Manual Tester, SQL', 'Fernway Labs', '110–130 PLN/h', '6/7'],
]

const og = page(`
<header>
  <div class="logo">${MARK}<span>JOffers</span></div>
  <h1>QA jobs, scored for you.</h1>
</header>
<ul>${ROWS.map(([age, title, company, pay, fit]) => `
  <li><b class="age">${age}</b><span><strong>${title}</strong> ${company}</span><b>${pay}</b><b class="fit">${fit}</b></li>`).join('')}
</ul>`, `
body{display:flex;flex-direction:column;background:${light('surface')};color:${light('fg')};font-family:Inter,sans-serif;font-feature-settings:'tnum'}
header{display:flex;flex-direction:column;justify-content:space-between;height:342px;padding:48px 64px 44px;background:${light('bar')};color:${light('on-bar')}}
/* The mark's own square is the bar's yellow, so its bars line up with the headline. */
.logo{display:flex;align-items:center;gap:14px;margin-left:-14px;font-size:44px;font-weight:700;letter-spacing:-0.03em}
.logo svg{width:64px;height:64px}
/* Sized for a ~300 px wide preview card, where everything shrinks to a quarter. */
h1{font-size:100px;line-height:104px;font-weight:800;letter-spacing:-0.05em;white-space:nowrap}
ul{flex:1;display:flex;flex-direction:column;padding:0 64px;list-style:none}
li{flex:1;display:grid;grid-template-columns:120px 1fr auto 110px;align-items:center;font-size:32px;color:${light('fg-muted')};border-bottom:2px solid ${light('line')}}
li:last-child{border:0}
strong,b{font-weight:700;color:${light('fg')}}
strong{margin-right:10px}
.age{justify-self:start;padding:4px 14px;border-radius:8px;background:${light('signal')};color:${light('on-signal')}}
.fit{text-align:right;font-size:40px;color:${light('success')}}
`)

const ASSETS = [
  // Safari before 26 ignores SVG favicons (the plan §3 floor is 17.5).
  { file: 'favicon-32.png', size: 32, html: page(MARK), transparent: true },
  // iOS rounds the corners itself and shows transparency as black.
  { file: 'apple-touch-icon.png', size: 180, html: page(fullBleed(0.6)) },
  { file: 'icon-192.png', size: 192, html: page(MARK), transparent: true },
  { file: 'icon-512.png', size: 512, html: page(MARK), transparent: true },
  // Maskable: the ring stays well inside the 80% safe-zone circle (plan §2.1).
  { file: 'maskable-512.png', size: 512, html: page(fullBleed(0.52)) },
  { file: 'og.png', size: [1200, 630], html: og, maxBytes: 300_000 },
]

const browser = await chromium.launch()
try {
  for (const { file, size, html, transparent = false, maxBytes } of ASSETS) {
    const [width, height] = Array.isArray(size) ? size : [size, size]
    const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 })
    const tab = await context.newPage()
    await tab.setContent(html)
    await tab.evaluate(() => document.fonts.ready)
    const path = web(`public/${file}`)
    await tab.screenshot({ path, omitBackground: transparent })
    await context.close()
    const bytes = statSync(path).size
    if (maxBytes && bytes > maxBytes) throw new Error(`${file} is ${bytes} B, over its ${maxBytes} B budget`)
    console.log(`${file.padEnd(22)} ${width}×${height}  ${(bytes / 1000).toFixed(1)} kB`)
  }

  // A standalone SVG can't use web fonts, so the wordmark ships as outlines:
  // Inter 700, −0.03em, caps (0.727 em) centred on the mark, 10 px after it.
  const fg = token('fg')
  const wordmark = await outlineText(browser, {
    text: 'JOffers',
    fontFace: FONT_FACE,
    style: 'font-family:Inter;font-weight:700;letter-spacing:-0.03em',
    size: 22,
  })
  const width = Math.ceil(42 + wordmark.right)
  const inner = MARK.replace(/^<svg[^>]*>\n/, '').replace(/<\/svg>\s*$/, '')
  writeFileSync(web('brand/logo.svg'), `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="32" viewBox="0 0 ${width} 32">
  <title>JOffers</title>
  <style>@media (prefers-color-scheme: dark) { .wordmark { fill: ${fg.dark} } }</style>
${inner}  <path class="wordmark" fill="${fg.light}" transform="translate(42 24)" d="${wordmark.d}"/>
</svg>
`)
  console.log(`logo.svg               ${width}×32  wordmark outlined`)
} finally {
  await browser.close()
}

// The favicon is the mark itself; brand.spec checks the two stay identical.
copyFileSync(web('brand/mark.svg'), web('public/favicon.svg'))
console.log('favicon.svg            copied from brand/mark.svg')
