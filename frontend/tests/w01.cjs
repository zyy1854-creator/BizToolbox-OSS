const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
;(async () => {
  const origin = process.env.BIZ_ORIGIN
  assert.equal(process.env.BIZ_E2E_TEST, 'disposable', 'Use a disposable W01 deployment only')
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const password = process.env.BIZ_E2E_PASSWORD
  assert(password?.length >= 16)
  const offline = process.argv.includes('--offline')
  const browser = await chromium.launch({
    executablePath: process.env.BIZ_CHROMIUM || undefined,
    headless: true,
  })
  const page = await browser.newPage({ viewport: { width: 1366, height: 800 } })
  // Simulate the clipboard within this page without touching the host clipboard.
  await page.addInitScript(() => {
    let clipboard = ''
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        async writeText(value) {
          clipboard = value
        },
        async readText() {
          return clipboard
        },
      },
    })
  })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const marker = 'w01-local-input-' + require('node:crypto').randomUUID()
  page.on('request', (req) => {
    if (req.url().includes(marker) || req.postData()?.includes(marker)) errors.push('Tool input leaked')
  })
  const exact = (label) => page.getByRole('button', { name: label, exact: true })
  const click = (label) => exact(label).click()
  const wait = async (label) => page.getByText(label, { exact: true }).first().waitFor({ timeout: 6500 })
  const login = async (name, pw) => {
    await page.getByPlaceholder('输入登录名').fill(name)
    await page.getByPlaceholder('输入密码').fill(pw)
    await click('登录')
  }
  page.setDefaultTimeout(6000)
  async function localTool() {
    await wait('JSON 格式化')
    await page.getByRole('link', { name: 'JSON 格式化' }).click()
    await page.getByLabel('JSON 输入').fill(JSON.stringify({ day: 1, marker }))
    await click('格式化')
    assert.match(await page.getByLabel('JSON 结果').inputValue(), /\n  "day": 1/)
    await click('复制结果')
    await page.waitForFunction(async (tag) => (await navigator.clipboard.readText()).includes(tag), marker)
    await click('树形预览')
    await page.locator('.tree').getByText(marker, { exact: false }).first().waitFor()
    await page.getByLabel('JSON 输入').fill('{"a":}')
    await click('压缩')
    await page.getByRole('alert').filter({ hasText: '格式有误' }).waitFor()
    assert.equal(await page.getByLabel('JSON 结果').inputValue(), '')
    await click('清空')
  }
  try {
    let ready = false
    for (let i = 0; i < 120; i++) {
      try {
        const r = await page.request.get(origin + '/api/health', { timeout: 2000 })
        if (r.ok()) {
          const health = await r.json()
          if (
            health.worker === (offline ? 'offline' : 'ok') &&
            health.maintenance === 'ok' &&
            health.database === 'ok' &&
            health.api === 'ok'
          ) {
            ready = true
            break
          }
        }
      } catch {}
      await page.waitForTimeout(350)
    }
    assert(ready, 'Services did not reach expected state')
    await page.goto(origin)
    if (offline) {
      await wait('行知科技')
      await login('manager', password)
      await localTool()
      await click('服务状态')
      await page.locator('.row.setting').filter({ hasText: '转换进程' }).getByText('离线').waitFor()
      assert.deepEqual(errors, [])
      console.log('Worker offline, API restarted, local JSON passed')
      return
    }
    await wait('初始化工作台')
    const inputs = page.locator('.entry input')
    for (const [i, value] of ['行知科技', process.env.BIZ_SETUP_KEY, 'manager', password].entries())
      await inputs.nth(i).fill(value)
    await click('创建并进入工作台')
    await localTool()
    if (process.env.BIZ_START_TIME) {
      const seconds = Math.ceil(Date.now() / 1000 - Number(process.env.BIZ_START_TIME))
      console.log('First login after image preparation (s)', seconds)
      assert(seconds >= 0 && seconds <= 600)
    }
    await click('复制直达链接')
    await page.waitForFunction(
      async (expected) => (await navigator.clipboard.readText()) === expected,
      origin + '/tools/json-formatter',
    )
    await click('全部工具')
    const search = page.getByLabel('搜索工具')
    await search.fill('QR Code')
    assert.equal(await page.getByRole('link', { name: 'JSON 格式化' }).count(), 0)
    await search.fill('nothing matches')
    await click('清空条件')
    await click('办公')
    await page.getByRole('link', { name: '二维码生成' }).click()
    await page.waitForURL(origin + '/tools/qr-generate')
    await page.reload()
    const qr = page.getByLabel('二维码内容')
    await qr.fill('企业工具箱' + marker)
    await qr.press('Control+Enter')
    await page.locator('canvas').waitFor()
    const download = page.waitForEvent('download')
    await click('下载 PNG')
    assert.equal((await download).suggestedFilename(), 'qrcode.png')
    await qr.fill('字'.repeat(2400))
    await click('生成二维码')
    await page.getByText(/内容超出容量/).waitFor()
    assert(await exact('下载 PNG').isDisabled())
    await click('工具管理')
    const row = page.locator('form.tool-pref').filter({ hasText: '二维码生成' })
    await row.getByText('1 次', { exact: true }).waitFor()
    await row.getByRole('switch').locator('..').click()
    await row.getByRole('button', { name: '保存' }).click()
    await wait('工具设置已保存')
    await page.goto(origin + '/tools/qr-generate')
    await wait('JSON 格式化')
    assert.equal(page.url(), origin + '/')
    assert.equal(await page.getByRole('link', { name: '二维码生成' }).count(), 0)
    assert.equal((await page.request.get(origin + '/api/tools/qr-generate')).status(), 404)
    await click('工具管理')
    await row.getByRole('switch').locator('..').click()
    await row.getByRole('spinbutton').fill('1')
    await row.getByRole('button', { name: '保存' }).click()
    await wait('工具设置已保存')
    await click('工作台')
    await page.getByRole('link', { name: '二维码生成' }).waitFor()
    assert.equal(await page.getByRole('link').first().textContent(), '二维码生成')
    await click('平台设置')
    await wait('文件策略')
    await page.getByRole('switch', { name: '软件中心' }).locator('..').click()
    await click('保存设置')
    await wait('设置已保存')
    await click('软件中心')
    await wait('暂无软件版本')
    await click('平台设置')
    await page.getByRole('switch', { name: '软件中心' }).locator('..').click()
    await click('保存设置')
    await exact('软件中心').waitFor({ state: 'hidden' })
    await page.goto(origin + '/software')
    await wait('JSON 格式化')
    assert.equal(page.url(), origin + '/')
    assert.equal((await page.request.get(origin + '/api/modules/software')).status(), 403)
    await click('服务状态')
    await page.locator('.badge').filter({ hasText: '正常' }).nth(3).waitFor()
    assert.equal(await page.locator('.badge').filter({ hasText: '正常' }).count(), 4)
    await click('账号管理')
    await click('创建账号')
    const fields = page.locator('dialog input:not([type=checkbox])')
    for (const [i, v] of ['mira', '小米', password + '-temp'].entries()) await fields.nth(i).fill(v)
    await click('确认')
    await wait('小米')
    await click('退出登录')
    await wait('使用本地账号登录工作台')
    await page.setViewportSize({ width: 390, height: 844 })
    await login('mira', password + '-temp')
    await wait('首次登录，请先修改临时密码')
    for (const [i, v] of [password + '-temp', password + '-new'].entries())
      await page.locator('form.narrow input').nth(i).fill(v)
    await click('修改并重新登录')
    await login('mira', password + '-new')
    await wait('JSON 格式化')
    assert.equal(await exact('账号管理').count(), 0)
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await click('退出登录')
    await wait('使用本地账号登录工作台')
    await page.goto(origin + '/tools/qr-generate')
    await login('mira', password + '-new')
    await page.getByLabel('二维码内容').waitFor()
    assert.equal(await qr.inputValue(), '')
    const theme = page.getByLabel('主题')
    for (const value of ['light', 'dark', 'auto']) {
      await theme.selectOption(value)
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    }
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
    assert(!page.url().includes(marker))
    assert(
      !(await page.evaluate((text) => JSON.stringify([localStorage, sessionStorage]).includes(text), marker)),
    )
    assert.deepEqual(errors, [])
    console.log('browser checks passed')
  } catch (e) {
    console.error(errors)
    throw e
  } finally {
    await browser.close()
  }
})().catch((e) => {
  console.error(e.message)
  process.exitCode = 1
})
