import { execFileSync } from 'node:child_process'
import { expect, test } from 'playwright/test'

test('analyst submits once and can reopen and clone the saved worker result', async ({ page, baseURL }) => {
  const container = process.env.RISKLENS_CHECK_CONTAINER
  if (!container || !/^[a-f0-9]{64}$/.test(container)) throw new Error('Use npm run test:e2e')
  // Keep the synthetic session in the runner. No browser storage state, test
  // login endpoint or change to production cookie or CSRF policy is needed.
  const session = execFileSync(
    'docker',
    ['exec', '-i', '-w', '/app/tests', container, 'python', '-'],
    {
      input: [
        'import httpx',
        'from synthetic_auth import login, SESSION',
        'client = httpx.AsyncClient(base_url="http://test")',
        'login(client)',
        'print(client.cookies.get(SESSION), end="")',
      ].join('\n'),
      encoding: 'utf8',
      timeout: 15000,
    },
  )
  if (!/^[A-Za-z0-9_-]{43}$/.test(session)) throw new Error('Synthetic session unavailable')
  let submitted = 0
  if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) throw new Error('Local test only')
  await page.route(baseURL + '/api/**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (req.method() === 'POST' && url.pathname === '/api/experiments') submitted++
    const headers = req.headers()
    if (headers.origin === baseURL) headers.origin = 'https://research.invalid'
    // Only send the fixture cookie to the isolated private API. Do not follow redirects.
    const response = await fetch('http://127.0.0.1:18081' + url.pathname + url.search, {
      method: req.method(),
      headers: { ...headers, cookie: '__Host-risklens=' + session },
      body: req.postData(),
      redirect: 'error',
      signal: AbortSignal.timeout(10000),
    })
    await route.fulfill({
      status: response.status,
      contentType: 'application/json',
      body: await response.text(),
    })
  })
  await page.goto('/simulate')
  await page.getByRole('combobox', { name: /Snapshot/ }).selectOption('201012')
  await page.getByRole('radio', { name: '120 DPD' }).check()
  await page.getByRole('radio', { name: '5', exact: true }).check()
  await page.getByRole('button', { name: 'Run experiment' }).click()
  const results = page.getByRole('table', { name: 'Method comparison' }).locator('tbody tr')
  await expect(results).toHaveCount(4, { timeout: 60000 })
  const detail = page.url()
  await page.getByText('All experiments').click()
  await page.getByRole('link', { name: /^Run / }).first().click()
  await expect(page).toHaveURL(detail)
  await page.reload()
  await expect(results).toHaveCount(4)
  await page.getByText('Clone settings').click()
  await expect(page.getByRole('radio', { name: '120 DPD' })).toBeChecked()
  await expect(page.getByRole('radio', { name: '5', exact: true })).toBeChecked()
  expect(submitted).toBe(1)
})
