const assert = require('node:assert/strict')
const { chromium } = require('playwright-core')
const path = require('node:path')
const fs = require('node:fs')
const { randomUUID } = require('node:crypto')
async function main() {
  const origin = process.env.BIZ_ORIGIN
  const offline = process.argv.includes('--offline')
  assert.equal(process.env.BIZ_E2E_TEST, 'disposable')
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const response = await fetch(origin + '/api/bootstrap', { redirect: 'error', signal: AbortSignal.timeout(8000) })
  assert.equal(response.status, 200)
  assert.equal((await response.json()).offline, offline, 'Deployment mode mismatch. Use --offline only for an offline kit.')
  const browser = await chromium.launch({ executablePath: process.env.BIZ_CHROMIUM || undefined })
  const page = await browser.newPage({ viewport: { width: 390, height: 810 } })
  const errors = [],
    marker = randomUUID()
  page.setDefaultTimeout(7500)
  page.on('pageerror', (err) => errors.push(err.message))
  page.on('request', (req) => {
    if (req.url().includes(marker) || req.postData()?.includes(marker)) errors.push('local data leaked')
  })
  page.on('console', (entry) => {
    if (entry.text().includes(marker)) errors.push('console leaked')
  })
  const button = (name) => page.getByRole('button', { name, exact: true })
  const open = async (id) => {
    await page.goto(origin + '/tools/' + id)
    await page.locator('main .card').first().waitFor()
  }
  const result = page.locator('textarea[readonly]')
  const run = async () => button('开始处理').click()
  try {
    await page.goto(origin)
    await page.getByPlaceholder('输入登录名').fill('manager')
    await page.getByPlaceholder('输入密码').fill(process.env.BIZ_E2E_PASSWORD)
    await button('登录').click()
    await page.getByText('30 个工具').waitFor()
    const urls = await page.locator('.tool a').evaluateAll((a) => a.map((x) => x.pathname))
    assert.equal(urls.length, 30)
    for (const [i, url] of urls.entries()) {
      await open(url.slice(7))
      await page.getByLabel('主题').selectOption(['light', 'dark', 'auto'][i % 3])
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), url)
    }
    if (process.env.BIZ_WITH_OFFICE !== '1') {
      await open('word-to-pdf')
      await page.getByText(/未安装 LibreOffice/).waitFor()
      assert(await button('提交转换').isDisabled())
    }
    if (process.env.BIZ_WITH_OCR !== '1') {
      await open('pdf-to-word')
      assert(await page.getByLabel(/启用扫描件识别/).isDisabled())
    }
    await open('password-generator')
    await button('生成').click()
    assert.equal((await result.inputValue()).length, 12)
    await button('清空').click()
    assert.equal(await result.inputValue(), '')
    await open('base64')
    await page.getByLabel('输入文本').fill(marker)
    await run()
    assert.equal(await result.inputValue(), Buffer.from(marker).toString('base64'))
    assert(!(await page.evaluate((m) => JSON.stringify([localStorage, sessionStorage]).includes(m), marker)))
    await open('regex')
    await page.getByLabel('正则表达式').fill('[0-9]+')
    await page.getByLabel('待匹配文本').fill('a12b3')
    await run()
    await page.waitForFunction(() => document.querySelector('textarea[readonly]').value.includes('12'))
    await page.getByLabel('正则表达式').fill('(a+)+$')
    await page.getByLabel('待匹配文本').fill('a'.repeat(48) + '!')
    await run()
    await button('停止').click()
    assert.equal(await result.inputValue(), '')
    await run()
    await page.getByText(/匹配超时/).waitFor()
    await open('file-hash')
    await page
      .locator('input[type=file]')
      .setInputFiles({ name: 'abc.bin', mimeType: 'application/octet-stream', buffer: Buffer.from('abc') })
    await run()
    await page.waitForFunction(() =>
      document.querySelector('textarea[readonly]').value.startsWith('ba7816bf'),
    )
    await open('qr-generate')
    await page.getByLabel('二维码内容').fill('企业工具箱')
    await page.locator('.card .primary').first().click()
    const png = await page.locator('canvas').evaluate((c) => c.toDataURL().split(',')[1])
    const file = { name: 'qr.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64') }
    await open('qr-decode')
    await page.locator('input[type=file]').setInputFiles(file)
    await button('识别二维码').click()
    await result.waitFor()
    assert.equal(await result.inputValue(), '企业工具箱')
    for (const tool of ['image-compress', 'image-resize', 'image-convert']) {
      await open(tool)
      await page.locator('input[type=file]').setInputFiles(file)
      if (tool === 'image-resize') await page.locator('input[type=number]').fill('160')
      if (tool === 'image-convert') await page.locator('form select').selectOption('jpeg')
      await button('处理图片').click()
      await page.getByText('下载图片').waitFor()
      const w = await page.locator('img[alt=结果预览]').evaluate(async (img) => {
        await img.decode()
        return img.naturalWidth
      })
      if (tool === 'image-resize') assert.equal(w, 160)
      if (tool === 'image-convert') {
        const [jpg] = await Promise.all([page.waitForEvent('download'), page.getByText('下载图片').click()])
        assert.equal(jpg.suggestedFilename(), 'result.jpeg')
        assert.equal(
          fs
            .readFileSync(await jpg.path())
            .subarray(0, 3)
            .toString('hex'),
          'ffd8ff',
        )
      }
    }
    if (process.env.BIZ_W06_SAMPLES) {
      const pick = async (name) =>
        page.locator('input[type=file]').setInputFiles(path.resolve(process.env.BIZ_W06_SAMPLES, name))
      const image = async (name, tool, format, configure) => {
        await open(tool)
        await pick(name)
        if (format) await page.locator('form select').selectOption(format)
        if (configure) await configure()
        await button('处理图片').click()
        await page.getByText('下载图片').waitFor()
        return page.locator('img[alt=结果预览]').evaluate(async (img) => {
          await img.decode()
          const ctx = document.createElement('canvas').getContext('2d')
          ctx.drawImage(img, 0, 0)
          return [img.naturalWidth, img.naturalHeight, ...ctx.getImageData(0, 0, 1, 1).data]
        })
      }
      const compressed = await image('photo.jpg', 'image-compress', 'jpeg', () =>
        page.locator('input[type=range]').fill('35'),
      )
      assert.deepEqual(compressed.slice(0, 2), [480, 320])
      const resized = await image('red.png', 'image-resize', 'png', () =>
        page.locator('input[type=number]').fill('160'),
      )
      assert.deepEqual(resized.slice(0, 2), [160, 90])
      await pick('pixels.png')
      // The W00 input is only 1001 x 1000. Exercise the actual 24 MP output limit.
      await page.locator('input[type=number]').fill('5000')
      await button('处理图片').click()
      await page.locator('form [role=alert]').filter({ hasText: '2400 万像素' }).waitFor()
      assert.equal(await page.locator('img[alt=结果预览]').count(), 0)
      await open('image-compress')
      await pick('broken.png')
      await button('处理图片').click()
      await page.locator('form [role=alert]').waitFor()
      assert.deepEqual((await image('oriented.jpg', 'image-resize')).slice(0, 2), [180, 320])
      assert.equal((await image('alpha.png', 'image-compress', 'webp')).at(-1), 0)
      assert.deepEqual((await image('alpha.png', 'image-convert', 'jpeg')).slice(2), [255, 255, 255, 255])
      await pick('broken.png')
      await button('处理图片').click()
      await page.locator('form [role=alert]').waitFor()
      assert.equal(await page.locator('img[alt=结果预览]').count(), 0)
      await open('qr-decode')
      await pick('qr-link.png')
      await button('识别二维码').click()
      if (offline) {
        await page.getByText('离线模式下无法打开链接').waitFor()
        assert.match(await result.inputValue(), /example\.invalid/)
        assert.equal(await button('打开 example.invalid').count(), 0)
      } else {
        await button('打开 example.invalid').waitFor()
        page.once('dialog', (dialog) => dialog.dismiss())
        await button('打开 example.invalid').click()
        assert.equal(page.context().pages().length, 1)
      }
      await pick('red.png')
      await button('识别二维码').click()
      await page.getByText(/未识别出二维码/).waitFor()
      assert.equal(await result.count(), 0)
    }
    if (process.env.BIZ_TEST_ARTIFACTS) {
      await page.setViewportSize({ width: 1280, height: 800 })
      await open('pdf-split')
      await page.getByLabel('主题').selectOption('light')
      await page.screenshot({ path: path.resolve(process.env.BIZ_TEST_ARTIFACTS, 'pdf-split.png') })
      await open('amount-uppercase')
      await page.getByLabel('金额（元）').fill('123.45')
      await run()
      await page.getByLabel('主题').selectOption('dark')
      await page.screenshot({ path: path.resolve(process.env.BIZ_TEST_ARTIFACTS, 'amount.png') })
      await page.getByLabel('主题').selectOption('auto')
      await page.setViewportSize({ width: 390, height: 810 })
    }
    await open('excel-split')
    await page
      .getByLabel('选择文件', { exact: true })
      .setInputFiles(path.resolve(__dirname, '../../research/w00/samples/multi.xlsx'))
    const [submitted] = await Promise.all([
      page.waitForResponse((r) => r.url() === origin + '/api/jobs' && r.request().method() === 'POST'),
      button('提交转换').click(),
    ])
    assert.ok(submitted.ok(), 'Excel job submission failed: ' + submitted.status())
    const { id } = await submitted.json()
    assert.match(id, /^[a-f0-9-]{36}$/)
    const link = page.locator('article.job a[href="/api/jobs/' + id + '/result"]')
    await link.waitFor({ timeout: 45000 })
    assert.equal(await link.innerText(), '下载 ZIP')
    const [zip] = await Promise.all([page.waitForEvent('download'), link.click()])
    assert.match(zip.suggestedFilename(), /^excel-split-.*\.zip$/)
    assert.equal(
      fs
        .readFileSync(await zip.path())
        .subarray(0, 2)
        .toString(),
      'PK',
    )
    await page.goto(origin + '/manage-tools')
    await page.getByLabel('外链名称').fill('W06 资料库')
    await page.getByLabel(/HTTPS 地址/).fill('https://docs.example.org/guide')
    await button('新增外链').click()
    if (offline) {
      await page.locator('.links .row').getByText(/W06 资料库/).waitFor()
      await page.goto(origin)
      await page.getByText(/离线模式下外部链接不可用/).waitFor()
      assert.deepEqual(await (await page.request.get(origin + '/api/links')).json(), [])
      assert.equal(await page.locator('.links .row').count(), 0)
      assert.equal(await page.locator('.links a').count(), 0)
    } else {
      await page.locator('.links a').waitFor()
      await page.goto(origin)
      const link = page.locator('.links a').first()
      assert.equal(await link.getAttribute('rel'), 'noopener noreferrer')
      assert.equal(await link.getAttribute('href'), 'https://docs.example.org/guide')
      assert.match(await link.innerText(), /docs.example.org/)
      // Intercept the first request of the new window before leaving the browser.
      let sent
      await page.context().route('https://docs.example.org/**', async (route) => {
        sent = await route.request().allHeaders()
        await route.fulfill({ status: 200, contentType: 'text/plain', body: 'local fixture' })
      })
      const opened = page.context().waitForEvent('page', { timeout: 6000 })
      await link.click()
      const target = await opened
      await target.waitForLoadState()
      assert.equal(await target.evaluate(() => window.opener === null), true)
      assert.equal(target.url(), 'https://docs.example.org/guide')
      for (const key of ['cookie', 'authorization', 'x-csrf-token', 'referer'])
        assert.equal(sent[key], undefined)
      await target.close()
    }
    await page.goto(origin + '/manage-tools')
    await page.locator('.links .row button').first().click()
    await button('删除外链').click()
    await button('保留').click()
    await button('删除外链').click()
    await button('确认删除').click()
    await page.getByText('外链已删除').waitFor()
    assert.deepEqual(errors, [])
    console.log('W06 browser checks passed')
  } finally {
    await browser.close()
  }
}
main().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
