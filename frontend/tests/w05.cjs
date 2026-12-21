// Run after the disposable W01 setup. Intercept all platform and SDK calls.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
;(async () => {
  const origin = process.env.BIZ_ORIGIN
  assert.equal(process.env.BIZ_E2E_TEST, 'disposable')
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({
    executablePath: process.env.BIZ_CHROMIUM || undefined,
    headless: true,
  })
  try {
    const errors = []
    const providers = ['local', 'dingtalk', 'feishu', 'wecom']
    for (const provider of ['dingtalk', 'feishu', 'wecom']) {
      const ua = { dingtalk: 'DingTalk/7.1.0', feishu: 'Lark/7', wecom: 'wxwork/4' }[provider]
      const page = await browser.newPage({
        userAgent: 'Mozilla/5.0 ' + ua,
        viewport: { width: 375, height: 770 },
      })
      page.setDefaultTimeout(6000)
      page.on('pageerror', (e) => errors.push(e.message))
      await page.addInitScript(() => {
        window.__useNativeSDK = true
        window.__ddSDK = {
          setAPI() {},
          invokeAPI(name, params) {
            if (!name.includes('requestAuthCode') || params.corpId !== 'org' || params.clientId !== 'app')
              throw new Error('bad SDK arguments')
            return Promise.resolve({ code: 'synthetic-code' })
          },
        }
      })
      const starts = []
      let completions = 0
      await page.route('**/*', async (route) => {
        const req = route.request(),
          url = new URL(req.url())
        if (url.origin !== origin) {
          errors.push('external request')
          return route.abort()
        }
        if (url.pathname === '/api/auth/providers') return route.fulfill({ json: providers })
        if (url.pathname === '/api/auth/' + provider + '/start') {
          starts.push(req.postDataJSON())
          return route.fulfill({
            json:
              provider === 'dingtalk'
                ? { state: 'test', corpId: 'org', clientId: 'app' }
                : { url: origin + '/?identity=cancelled' },
          })
        }
        if (url.pathname === '/api/auth/dingtalk/complete') {
          completions++
          assert.deepEqual(req.postDataJSON(), { state: 'test', code: 'synthetic-code' })
          return route.fulfill({ json: { redirect: '/?identity=cancelled' } })
        }
        return route.continue()
      })
      await page.goto(origin + '/workbench/' + provider)
      await page.getByText('授权已取消，可重新发起').waitFor()
      assert.deepEqual(starts, [{ intent: 'login', channel: 'workbench', return_to: '/' }])
      assert.equal(completions, provider === 'dingtalk' ? 1 : 0)
      assert.equal(page.url(), origin + '/')
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
      await page.close()
    }
    const page = await browser.newPage()
    page.setDefaultTimeout(6000)
    const button = (name) => page.getByRole('button', { name, exact: true })
    page.on('pageerror', (e) => errors.push(e.message))
    await page.goto(origin + '/tools/json-formatter')
    await page.getByPlaceholder('输入登录名').waitFor()
    assert.equal(await button('飞书').count(), 0)
    const posted = []
    await page.route('**/api/auth/providers', (route) => route.fulfill({ json: providers }))
    await page.route('**/api/auth/feishu/start', (route) => {
      const body = route.request().postDataJSON()
      posted.push(body)
      if (body.intent === 'bind') assert(route.request().headers()['x-csrf-token'])
      return route.fulfill({
        json: {
          url: origin + body.return_to + '?identity=' + (body.intent === 'bind' ? 'bound' : 'cancelled'),
        },
      })
    })
    await page.reload()
    await button('飞书').click()
    await page.getByText('授权已取消，可重新发起').waitFor()
    assert.equal(page.url(), origin + '/tools/json-formatter')
    await page.getByPlaceholder('输入登录名').fill('manager')
    await page.getByPlaceholder('输入密码').fill(process.env.BIZ_E2E_PASSWORD)
    await button('登录').click()
    await page.getByLabel('JSON 输入').waitFor()
    await page.route('**/api/auth/identities', (route) =>
      route.fulfill({ json: { available: ['feishu', 'wecom'], linked: ['wecom'] } }),
    )
    await button('身份绑定').click()
    await button('绑定飞书').click()
    await button('解除绑定').click()
    await button('取消').click()
    assert.deepEqual(posted, [
      { intent: 'login', channel: 'browser', return_to: '/tools/json-formatter' },
      { intent: 'bind', channel: 'browser', return_to: '/identities' },
    ])
    await button('退出登录').click()
    await page.getByPlaceholder('输入登录名').waitFor()
    assert.deepEqual(errors, [])
    console.log('Enterprise UI checks passed (simulated authorization)')
  } finally {
    await browser.close()
  }
})().catch((e) => {
  console.error(e.message)
  process.exitCode = 1
})
