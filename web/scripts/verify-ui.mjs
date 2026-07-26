import fs from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'

const baseUrl = process.env.VERIFY_URL || 'http://127.0.0.1:4173'
const outputDir = process.env.VERIFY_OUTPUT || 'E:\\tmp\\mineru-web-verify'

await fs.mkdir(outputDir, { recursive: true })

async function fileExists(filePath) {
  try {
    await fs.access(filePath)
    return true
  } catch {
    return false
  }
}

async function launchOptions() {
  if (await fileExists(chromium.executablePath())) {
    return { executablePath: chromium.executablePath() }
  }
  const browserRoot = path.join(process.env.LOCALAPPDATA || '', 'ms-playwright')
  const entries = await fs.readdir(browserRoot)
  const candidates = entries
    .filter((entry) => /^chromium-\d+$/.test(entry))
    .sort((a, b) => Number(b.split('-')[1]) - Number(a.split('-')[1]))
  for (const directory of candidates) {
    const executablePath = path.join(browserRoot, directory, 'chrome-win64', 'chrome.exe')
    if (await fileExists(executablePath)) return { executablePath }
  }
  return {}
}

const browser = await chromium.launch(await launchOptions())
const problems = []

async function createPage(viewport) {
  const page = await browser.newPage({ viewport, deviceScaleFactor: 1 })
  page.on('pageerror', (error) => problems.push(`pageerror: ${error.message}`))
  page.on('console', (message) => {
    if (message.type() === 'error') {
      problems.push(`console: ${message.text()} ${message.location().url || ''}`)
    }
  })
  page.on('requestfailed', (request) => {
    if (!request.url().startsWith('data:')) {
      problems.push(`requestfailed: ${request.url()} ${request.failure()?.errorText || ''}`)
    }
  })
  page.on('response', (response) => {
    if (response.status() >= 400) {
      problems.push(`response: ${response.status()} ${response.url()}`)
    }
  })
  return page
}

async function visit(page, hash, screenshotName) {
  await page.goto(`${baseUrl}/${hash}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(250)
  await page.screenshot({
    path: path.join(outputDir, screenshotName),
    fullPage: true,
  })
}

const desktop = await createPage({ width: 1440, height: 1000 })
await visit(desktop, '#/', 'overview-desktop.png')

await visit(desktop, '#/runs', 'runs-desktop.png')
await desktop.locator('.filter-bar input[type="search"]').fill('quality296')
await desktop.waitForTimeout(100)
const filteredRows = await desktop.locator('.runs-table tbody tr').count()
if (filteredRows !== 1) problems.push(`interaction: run filter expected 1 row, got ${filteredRows}`)

await desktop.locator('.runs-table tbody tr').first().locator('a').first().click()
await desktop.waitForLoadState('networkidle')
await desktop.locator('.detail-tabs button').nth(1).click()
if (!(await desktop.locator('.tasks-table').isVisible())) {
  problems.push('interaction: task detail tab did not open')
}
await desktop.locator('.detail-tabs button').nth(2).click()
if (!(await desktop.locator('.report-grid').isVisible())) {
  problems.push('interaction: report detail tab did not open')
}
await desktop.screenshot({
  path: path.join(outputDir, 'run-detail-desktop.png'),
  fullPage: true,
})

await visit(desktop, '#/comparisons', 'comparisons-desktop.png')

// The sample library is only published when the locked datasets are present.
// A fresh clone does not ship them, so the absence of samples is a valid state
// rather than a regression; only their contents are asserted when they exist.
const publishedSamples = await desktop.evaluate(
  () => (window.BENCH_DATA?.manifests?.perf_samples || []).length,
)
if (publishedSamples > 0) {
  await desktop.locator('.sample-trigger').click()
  const sampleRows = await desktop.locator('.sample-table tbody tr').count()
  if (sampleRows !== publishedSamples) {
    problems.push(
      `interaction: expected ${publishedSamples} downloadable samples, got ${sampleRows}`,
    )
  }
  const firstPdfHref = await desktop.locator('.sample-downloads a').first().getAttribute('href')
  if (firstPdfHref) {
    const pdfResponse = await desktop.request.get(new URL(firstPdfHref, baseUrl).href)
    if (!pdfResponse.ok() || !pdfResponse.headers()['content-type']?.includes('application/pdf')) {
      problems.push(`download: sample PDF is not available (${pdfResponse.status()})`)
    }
  } else {
    problems.push('download: sample PDF link is missing')
  }
  await desktop.screenshot({
    path: path.join(outputDir, 'comparison-samples-desktop.png'),
    fullPage: true,
  })
} else {
  console.log('sample library not published (datasets absent); skipping its checks')
}
await desktop.locator('.comparison-index > button').nth(1).click()
if (!(await desktop.locator('.comparison-stage').isVisible())) {
  problems.push('interaction: comparison selector did not update')
}

// Capacity planning: the mix calculator must actually recompute, otherwise the
// page would show a plausible but frozen number.
await visit(desktop, '#/capacity', 'capacity-desktop.png')
const readCapacity = () =>
  desktop.locator('.capacity-result > div').last().locator('strong').textContent()
const balanced = await readCapacity()
await desktop.locator('.preset-row button').nth(1).click()
await desktop.waitForTimeout(150)
const scanned = await readCapacity()
await desktop.locator('.preset-row button').nth(2).click()
await desktop.waitForTimeout(150)
const native = await readCapacity()
if (balanced === scanned || scanned === native) {
  problems.push(
    `interaction: capacity presets did not recompute (${balanced} / ${scanned} / ${native})`,
  )
}
await desktop.locator('.mix-number').first().fill('0')
await desktop.waitForTimeout(150)
const drainCards = await desktop.locator('.drain-grid > div').count()
if (drainCards < 1) problems.push('interaction: drain-rate cards missing')

await visit(desktop, '#/evidence', 'evidence-desktop.png')
await desktop.locator('.mode-switch button').nth(1).click()
if (!(await desktop.locator('.document-reader').isVisible())) {
  problems.push('interaction: documents mode did not open')
}

const mobile = await createPage({ width: 390, height: 844 })
await visit(mobile, '#/capacity', 'capacity-mobile.png')
const mobileOverflow = await mobile.evaluate(
  () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
)
if (mobileOverflow) problems.push('layout: capacity page scrolls horizontally on mobile')
await visit(mobile, '#/', 'overview-mobile.png')
await mobile.locator('.mobile-menu').click()
if (!(await mobile.locator('.sidebar.is-open').isVisible())) {
  problems.push('interaction: mobile navigation did not open')
}
await mobile.locator('.nav-item').nth(1).click()
await mobile.waitForLoadState('networkidle')
await mobile.screenshot({
  path: path.join(outputDir, 'runs-mobile.png'),
  fullPage: true,
})

await desktop.close()
await mobile.close()
await browser.close()

if (problems.length) {
  console.error(problems.join('\n'))
  process.exitCode = 1
} else {
  console.log(`UI verification passed; screenshots: ${outputDir}`)
}
