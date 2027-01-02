import { expect, test, type Page } from 'playwright/test'

async function fits(page: Page) {
  await page.evaluate(() => document.fonts.ready)
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBe(true)
}

test('keyboard state selection, frozen dashboard and equivalent table', async ({ page }) => {
  await page.goto('/')
  const ranks = page.locator('#review tbody th')
  await expect(ranks).toHaveCount(10)
  await fits(page)
  const metric = page.getByLabel('Map metric')
  await expect(metric.locator('option:disabled')).toHaveCount(2)
  const district = page.getByRole('button', { name: /^District of Columbia ·/ })
  await district.focus()
  await expect(page.getByRole('tooltip')).toBeVisible()
  await district.press('Enter')
  await expect(page.locator('.geo-details h3')).toContainText('District of Columbia')
  await page.getByRole('button', { name: /^Puerto Rico ·/ }).click()
  await expect(page.getByRole('link', { name: /Explore Portfolio PR_/ })).toBeVisible()
  await page.getByLabel('Ranking method').selectOption('total_balance')
  await expect(metric).toHaveValue('total_balance')
  const before = await ranks.allTextContents()
  const selected = await page
    .locator('.geo-main [data-review="selected"]')
    .evaluateAll((nodes) => nodes.map((node) => node.getAttribute('data-code')).sort())
  expect(selected).toEqual((await page.locator('#review .state').allTextContents()).sort())
  await page.getByRole('button', { name: 'Reveal historical outcomes' }).click()
  await expect(page.getByText('Strongest observed')).toBeVisible()
  expect(await ranks.allTextContents()).toEqual(before)
  await page.getByRole('button', { name: 'Table view' }).click()
  await expect(page.locator('table.equivalent tbody tr')).toHaveCount(4)
  await fits(page)
})

test('preset simulator, persistent portfolio filters and loan timeline', async ({ page }) => {
  await page.goto('/simulate')
  await page.getByRole('slider').press('End')
  await expect(page.locator('#comparison .score').filter({ hasText: '100.00%' })).toHaveCount(4)
  await expect(page.getByRole('button', { name: 'Run experiment' })).toHaveCount(0)
  await page.getByText(/View run details/).click()
  await expect(page.getByText('Preset result hash')).toBeVisible()
  await page.getByText(/Browse frozen portfolios/).click()
  await page.getByRole('button', { name: 'Next page' }).click()
  await expect(page.getByText('Page 2 of 2')).toBeVisible()
  await page.getByLabel('State / territory').selectOption('PR')
  await page.getByText('Apply filters').click()
  await expect(page.getByText('1 of 16 portfolios', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('State / territory')).toHaveValue('PR')
  await page.getByRole('link', { name: /Puerto Rico/ }).click()
  await page.reload()
  await page.getByRole('button', { name: 'Score formulas' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByRole('link', { name: 'View loan history' }).click()
  await expect(page.getByRole('table', { name: 'History through snapshot' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('table', { name: 'Outcome window' })).toBeVisible()
  await expect(page.locator('.loan-months tbody tr')).toHaveCount(18)
  await fits(page)
})

test('budget, blocked validation and signed B minus A identity', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Reveal historical outcomes' }).click()
  await page.getByRole('link', { name: /Compare review budgets/ }).click()
  await expect(page.getByRole('table', { name: /Selected results at K/ })).toBeVisible()
  await page.getByRole('button', { name: 'Signed capture formula' }).focus()
  await expect(page.getByRole('tooltip')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('slider').press('End')
  await expect(page.locator('.cmp-legend b').getByText('100.00%')).toHaveCount(4)
  await page.getByRole('link', { name: /Run quality/ }).click()
  await page.getByRole('button', { name: 'Run invalid example' }).click()
  await expect(page.getByText(/Publication blocked · synthetic example/)).toBeVisible()
  await page.getByRole('link', { name: 'Back to comparison' }).click()
  await page.getByRole('link', { name: 'Inspect disagreements' }).click()
  const table = page.getByRole('table', { name: 'Signed loss reconciliation' })
  async function difference() {
    await expect(page.getByText(/Reconciled ·/)).toBeVisible()
    const values = (await table.locator('tbody td').allTextContents()).map((amount) => {
      expect(amount).toMatch(/^[+-]?\$[\d,]+\.\d{2}$/)
      return Number(amount.replace(/[$,.]/g, ''))
    })
    const [b, a, delta, bOnly, aOnly, change] = values
    expect(change).toBe(bOnly - aOnly)
    expect(delta).toBe(b - a)
    expect(change).toBe(delta)
    return delta
  }
  await page.getByLabel('Method B', { exact: true }).selectOption('total_balance')
  await expect(table.getByRole('columnheader', { name: 'B · Total balance' })).toBeVisible()
  const forward = await difference()
  await page.getByRole('button', { name: 'Reverse methods' }).click()
  await expect(table.getByRole('columnheader', { name: 'A · Total balance' })).toBeVisible()
  expect((await difference()) + forward).toBe(0)
  await page.getByLabel('Method B', { exact: true }).selectOption('total_balance')
  await expect(page.getByText(/Identical picks/)).toBeVisible()
  await fits(page)
})

test('prebuilt aggregate reports and direct public denials', async ({ page, request }) => {
  for (const path of ['/api/experiments', '/api/backtests', '/api/uploads']) {
    expect((await request.post(path, { data: {} })).status()).toBe(403)
  }
  expect((await request.get('/api/admin/status')).status()).toBe(403)
  expect((await request.get('/api/artifacts/' + '0'.repeat(32))).status()).toBe(404)
  await page.goto('/experiments')
  await page.getByRole('combobox', { name: 'Run A', exact: true }).selectOption({ index: 2 })
  await page.getByRole('link', { name: 'Compare runs' }).click()
  await expect(page.getByRole('table', { name: 'Configuration changes' })).toBeVisible()
  for (const [name, extension] of [
    ['Printable PDF', '.pdf'],
    ['Aggregate CSV', '.csv'],
    ['Run manifest', '.json'],
  ]) {
    const pending = page.waitForEvent('download')
    await page.getByRole('button', { name, exact: true }).click()
    const file = await pending
    expect(file.suggestedFilename()).toMatch(/^mortgage-portfolio-signals-/)
    expect(file.suggestedFilename().endsWith(extension)).toBe(true)
    expect(await file.failure()).toBeNull()
    const stream = await file.createReadStream()
    let bytes = 0
    for await (const chunk of stream) bytes += chunk.length
    expect(bytes).toBeGreaterThan(100)
  }
  await fits(page)
})
test('outcome sorts cannot carry into snapshots or frozen ranks', async ({ page }) => {
  const runs = await (await page.request.get('/api/demo/runs')).json()
  const path = '/runs/' + runs[0].run_id + '/portfolios'
  const queries: URLSearchParams[] = []
  page.on('request', (r) => {
    const url = new URL(r.url())
    if (url.pathname === '/api' + path) queries.push(url.searchParams)
  })
  await page.goto(path + '?sort=net_loss_cents&direction=desc&page=2')
  const sort = page.getByLabel('Sort by')
  await expect(sort).toHaveValue('rank')
  await expect(page).toHaveURL(new RegExp('/portfolios$'))
  await expect(sort.locator('option[value="net_loss_cents"]')).toHaveCount(0)
  for (const view of ['Frozen ranks', 'Snapshot']) {
    await page.getByRole('button', { name: 'Subsequent outcomes', exact: true }).click()
    await sort.selectOption('net_loss_cents')
    await expect(sort).toHaveValue('net_loss_cents')
    await page.getByRole('button', { name: view, exact: true }).click()
    await expect(sort).toHaveValue('rank')
    await expect(page).not.toHaveURL(/net_loss_cents/)
  }
  expect(queries.some((q) => q.get('sort') === 'net_loss_cents')).toBe(true)
  expect(queries.every((q) => q.get('view') === 'outcomes' || !q.has('sort'))).toBe(true)
  await fits(page)
})

test('brand and navigation fit the available width', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveTitle('Mortgage Portfolio Signals')
  await expect(page.locator('#review tbody th')).toHaveCount(10)
  const width = page.viewportSize()!.width
  for (const w of width > 960 ? [width, 1024, 768] : [width]) {
    await page.setViewportSize({ width: w, height: 900 })
    const menu = page.getByRole('button', { name: 'Toggle navigation' })
    if (w <= 960) await menu.click()
    const brand = page.locator('.brand')
    await expect(brand).toHaveText('Mortgage Portfolio Signals')
    await expect(brand).toBeVisible()
    await expect(brand.locator('img')).toHaveJSProperty('naturalWidth', 32)
    await fits(page)
    expect(await brand.evaluate((el) => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)).toBe(true)
    await expect(page.getByRole('link', { name: 'Experiments', exact: true })).toBeVisible()
    if (w <= 960) await menu.click()
  }
})

test('signed-out direct links, annual preview and JSON errors', async ({ page, request }) => {
  const missing = await request.get('/api/no-such-route')
  expect(missing.status()).toBe(404)
  expect(missing.headers()['content-type']).toContain('application/json')
  expect((await request.get('/api/auth/session')).ok()).toBe(true)
  expect((await request.get('/api/catalog')).status()).toBe(403)
  if (process.env.MPS_TEST_API) {
    let sessions = 0
    await page.route('**/api/auth/session', async route => {
      sessions++
      if (sessions === 1) return route.fulfill({ status: 503 })
      if (sessions === 2) return route.fulfill({ contentType: 'text/html', body: '<html>Starting</html>' })
      return route.continue()
    })
    await page.goto('/?snapshot=200912')
    await expect(page.getByRole('status').filter({ hasText: /about a minute/ })).toBeVisible()
    await expect(page.locator('#review tbody th')).toHaveCount(10)
    expect(sessions).toBe(3)
    await page.unroute('**/api/auth/session')
  }
  await page.goto('/map?snapshot=200912')
  await expect(page.getByLabel('Map metric')).toBeVisible()
  await expect(page.getByLabel('US state map')).toBeVisible()
  await page.goto('/backtests')
  await expect(page.getByRole('table', { name: 'Development annual capture' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Historical backtests' })).toBeVisible()
  await fits(page)
})
