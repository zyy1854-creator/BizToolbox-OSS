// Run only against a disposable offline restoration of the W01/W06/W07 fixtures.
const { chromium } = require('playwright-core')
const { createHash } = require('node:crypto')
const assert = require('node:assert/strict')
const origin = process.env.BIZ_ORIGIN
async function main() {
  assert.equal(process.env.BIZ_E2E_TEST, 'disposable')
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({ executablePath: process.env.BIZ_CHROMIUM || undefined })
  const external = []
  try {
    for (const admin of [true, false]) {
      const page = await browser.newPage({ serviceWorkers: 'block' })
      page.setDefaultTimeout(12000)
      await page.context().route('**/*', (route) => {
        if (new URL(route.request().url()).origin === origin) return route.continue()
        external.push(new URL(route.request().url()).hostname)
        return route.abort()
      })
      const api = (path) => page.request.get(origin + '/api' + path, { maxRedirects: 0 })
      const data = async (path) => {
        const response = await api(path)
        assert.equal(response.status(), 200, path)
        return response.json()
      }
      const click = (name) => page.getByRole('button', { name, exact: true }).click()
      await page.goto(origin)
      assert.equal((await data('/bootstrap')).offline, true)
      assert.deepEqual(await data('/auth/providers'), ['local'])
      await page.getByText(/离线模式下仅支持本地登录/).waitFor()
      await page.getByPlaceholder('输入登录名').fill(admin ? 'manager' : 'mira')
      await page.getByPlaceholder('输入密码').fill(process.env.BIZ_E2E_PASSWORD + (admin ? '' : '-new'))
      await click('登录')
      await page.getByText('30 个工具').waitFor()
      assert.equal((await api('/admin/users')).status(), admin ? 200 : 403)
      assert.equal((await data('/settings')).retention_minutes, 42)
      assert.deepEqual(await data('/links'), [])
      if (admin) {
        const jobs = await data('/jobs')
        for (const state of ['succeeded', 'cancelled']) {
          const job = jobs.find((row) => row.expired && row.state === state)
          assert(job, state)
          assert.equal((await api('/jobs/' + job.id + '/result')).status(), 410)
        }
      }
      await page.getByRole('link', { name: 'JSON 格式化' }).click()
      await page.getByLabel('JSON 输入').fill('{"local":1}')
      await click('格式化')
      assert.match(await page.getByLabel('JSON 结果').inputValue(), /"local": 1/)
      await click('软件中心')
      await page.getByText('离线模式下官网不可用').waitFor()
      assert.equal(await page.locator('a[target=_blank]').count(), 0)
      const { items } = await data('/software')
      assert.equal(items.length, 2)
      for (const row of items) {
        const response = await api('/software/' + row.id + '/download?revision=' + row.revision)
        if (row.website) assert.equal(response.status(), 403)
        else {
          assert.equal(response.status(), 200)
          assert.equal(
            createHash('sha256')
              .update(await response.body())
              .digest('hex'),
            row.sha256,
          )
        }
      }
      await page.close()
    }
    assert.deepEqual(external, [])
    console.log(
      'Restored roles, offline login, JSON, download hashes, blocked websites and expired jobs passed',
    )
  } finally {
    await browser.close()
  }
}
main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
