const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const origin = process.env.BIZ_ORIGIN
const out = process.env.BIZ_TEST_ARTIFACTS
const queued = process.argv.includes('--queue')
async function main() {
  assert.equal(process.env.BIZ_E2E_TEST, 'disposable')
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({ executablePath: process.env.BIZ_CHROMIUM || undefined })
  const page = await browser.newPage({ viewport: { width: 1366, height: 820 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.setDefaultTimeout(12000)
  const button = (name) => page.getByRole('button', { name, exact: true })
  const shot = async (name) => {
    if (out) await page.screenshot({ path: path.join(out, name + '.png'), fullPage: true })
  }
  const first = page.locator('article.job').first()
  const state = async (text) => first.getByText(text, { exact: true }).waitFor()
  try {
    await page.goto(origin + (queued ? '/tools/image-to-pdf' : '/jobs'))
    await page.getByPlaceholder('输入登录名').fill('manager')
    await page.getByPlaceholder('输入密码').fill(process.env.BIZ_E2E_PASSWORD)
    await button('登录').click()
    if (queued) {
      await button('转换为 PDF').waitFor()
      const files = await page.evaluate(() =>
        ['#d4443a', '#245bc0'].map((color, i) => {
          const canvas = document.createElement('canvas')
          canvas.width = 640
          canvas.height = 440
          const ctx = canvas.getContext('2d')
          ctx.fillStyle = color
          ctx.fillRect(32, 32, 576, 376)
          ctx.fillStyle = 'white'
          ctx.font = 'bold 82px sans-serif'
          ctx.fillText(i ? '01 BLUE' : '02 RED', 100, 246)
          return canvas.toDataURL().split(',')[1]
        }),
      )
      await page.getByLabel('选择图片文件').setInputFiles(
        files.map((b, i) => ({
          buffer: Buffer.from(b, 'base64'),
          mimeType: 'image/png',
          name: i ? 'blue.png' : 'red.png',
        })),
      )
      const images = page.locator('.images li')
      await images.nth(1).dragTo(images.nth(0))
      await images.first().getByText('blue.png').waitFor()
      await shot('ordering')
      const sse = page.waitForResponse((r) => r.url().endsWith('/events'))
      await button('转换为 PDF').click()
      await state('排队中')
      assert.match((await sse).headers()['content-type'], /event-stream/)
      await page.route('**/events', (r) => r.abort())
      await page.reload()
      await state('排队中')
      await page.getByText('定时刷新').waitFor()
      await page.unroute('**/events')
      const reconnected = await page.waitForResponse((r) => r.url().endsWith('/events'), { timeout: 25000 })
      assert.match(reconnected.headers()['content-type'], /event-stream/)
      await button('取消任务').first().click()
      await state('已取消')
      await button('重试').first().click()
      await state('排队中')
      const parent = page.locator('article.job').nth(1)
      await parent.getByText('删除文件', { exact: true }).click()
      await parent.getByText('确认删除').click()
      await parent.getByText('文件已删除').waitFor()
      await page.setViewportSize({ width: 390, height: 844 })
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
      await shot('queue')
      console.log('Queue, drag order, SSE, polling, refresh, cancel and retry passed')
    } else {
      await state('已完成')
      await shot('completed')
      const result = first.getByRole('link', { name: '下载 PDF' })
      const url = origin + (await result.getAttribute('href'))
      const download = page.waitForEvent('download')
      await result.click()
      const file = await download
      assert.match(file.suggestedFilename(), /^images-.*\.pdf$/)
      const pdf = fs.readFileSync(await file.path())
      assert.equal(pdf.subarray(0, 5).toString(), '%PDF-')
      assert.equal((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g) || []).length, 2)
      if (out) await file.saveAs(path.join(out, 'ordered.pdf'))
      await first.getByText('删除文件', { exact: true }).click()
      await first.getByText('确认删除').click()
      await state('文件已删除')
      assert.equal((await page.request.get(url)).status(), 410)
      assert.equal((await page.request.get(origin + '/_results/' + '0'.repeat(32))).status(), 404)
      await button('图片转 PDF').click()
      await page.getByLabel('选择图片文件').setInputFiles({
        name: 'broken.png',
        mimeType: 'image/png',
        buffer: Buffer.from('89504e470d0a1a0a000000', 'hex'),
      })
      await button('转换为 PDF').click()
      await state('转换失败')
      await first.getByText(/图片损坏/).waitFor()
      assert.equal(await first.getByRole('link').count(), 0)
      console.log('Downloaded two pages, direct mapping blocked, old URL now 410')
    }
    assert.deepEqual(errors, [])
  } catch (e) {
    console.error(errors, await page.locator('[role=alert]').allTextContents())
    throw e
  } finally {
    await browser.close()
  }
}
main().catch((e) => {
  console.error(e.message)
  process.exitCode = 1
})
