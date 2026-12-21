const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { createHash } = require('node:crypto')

const origin = process.env.BIZ_ORIGIN
const offline = process.argv.includes('--offline')
const artifacts = process.env.BIZ_TEST_ARTIFACTS
const payload = Buffer.from('<script>throw Error("w07-untrusted")</script>')
const file = { name: 'private-source-w07.html', mimeType: 'text/html', buffer: payload }
const hash = createHash('sha256').update(payload).digest('hex')
const button = (page, name) => page.getByRole('button', { name, exact: true })
const click = (page, name) => button(page, name).click()
const dialog = (page) => page.getByRole('dialog')
const shot = async (page, name) => {
  if (artifacts) {
    await page.waitForFunction(() => !document.querySelector('.el-message'))
    await page.screenshot({ path: path.join(artifacts, name + '.png') })
  }
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
}
async function login(page, admin) {
  await page.goto(origin)
  await page.getByPlaceholder('输入登录名').fill(admin ? 'manager' : 'mira')
  await page.getByPlaceholder('输入密码').fill(process.env.BIZ_E2E_PASSWORD + (admin ? '' : '-new'))
  await click(page, '登录')
  await page.getByText('30 个工具').waitFor()
}
async function toggle(page, enabled) {
  await click(page, '平台设置')
  for (const name of ['软件中心', '工具分享']) {
    const item = page.getByRole('switch', { name })
    if ((await item.isChecked()) !== enabled) await item.locator('..').click()
  }
  const saved = page.waitForResponse(
    (r) => r.url() === origin + '/api/admin/settings' && r.request().method() === 'PUT',
  )
  await click(page, '保存设置')
  assert.equal((await saved).status(), 200)
  await button(page, '软件中心').waitFor({ state: enabled ? 'visible' : 'hidden' })
}
async function submit(page) {
  await dialog(page).locator('button.primary').click()
  await dialog(page).waitFor({ state: 'hidden' })
}
async function checkDownload(page) {
  const a = page.getByRole('link', { name: '下载附件' }).first()
  const pending = page.waitForEvent('download')
  await a.click()
  const download = await pending
  assert.deepEqual(fs.readFileSync(await download.path()), payload)
  assert(!download.suggestedFilename().includes('private-source'))
  const url = origin + (await a.getAttribute('href'))
  const res = await page.request.get(url)
  assert.equal(res.headers()['content-type'], 'application/octet-stream')
  assert.match(res.headers()['content-disposition'], /^attachment/)
  assert.equal(res.headers()['x-content-type-options'], 'nosniff')
  return url
}
async function main() {
  assert.equal(process.env.BIZ_E2E_TEST, 'disposable')
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const response = await fetch(origin + '/api/bootstrap', { redirect: 'error', signal: AbortSignal.timeout(8000) })
  assert.equal(response.status, 200)
  assert.equal((await response.json()).offline, offline, 'Deployment mode mismatch. Use --offline only for an offline kit.')
  const browser = await chromium.launch({
    executablePath: process.env.BIZ_CHROMIUM || undefined,
    // Observe the redirected request without resolving or contacting an external site.
    args: ['--no-proxy-server', '--host-resolver-rules=MAP office.example.org ~NOTFOUND'],
  })
  const admin = await browser.newPage({ viewport: { width: 1330, height: 850 } })
  const user = await browser.newPage({ viewport: { width: 390, height: 844 } })
  const errors = []
  for (const page of [admin, user]) {
    page.setDefaultTimeout(9000)
    page.on('pageerror', (e) => errors.push(e.message))
  }
  try {
    await login(admin, true)
    for (const m of ['software', 'sharing'])
      assert.equal((await admin.request.get(origin + '/api/' + m)).status(), 403)
    await toggle(admin, true)
    await click(admin, '软件中心')
    await admin.getByText('暂无软件版本').waitFor()
    await click(admin, '分类管理')
    await admin.getByLabel('分类名称').fill('办公协作')
    await click(admin, '新增分类')
    await admin.getByText('分类已保存').waitFor()
    await click(admin, '分类管理')
    await click(admin, '发布软件')
    const popup = dialog(admin)
    await popup.getByLabel('软件名称').fill('文档整理助手')
    await popup.getByLabel('版本号').fill('1.2.0')
    await popup.getByLabel('软件说明').fill('用于整理项目文档和归档目录。')
    await popup.getByLabel('授权说明').fill('内部试用，仅限本组织成员')
    await popup.locator('input[type=file]').setInputFiles(file)
    await popup.getByLabel(/预期 SHA/).fill(hash)
    await submit(admin)
    await admin.locator('summary').click()
    await admin.getByText(hash).waitFor()
    await click(admin, '发布软件')
    await popup.getByLabel('软件名称').fill('远程协作平台')
    await popup.getByLabel('版本号').fill('网页版')
    await popup.getByLabel('授权说明').fill('按官网条款使用')
    await popup.getByLabel('获取方式').selectOption('web')
    await popup.getByLabel('官网地址').fill('https://office.example.org/product')
    await submit(admin)
    if (offline) await admin.getByText('离线模式下官网不可用').waitFor()
    else await admin.getByRole('link', { name: '前往官网' }).waitFor()
    await shot(admin, 'software')
    await login(user, false)
    assert.equal(await button(user, '统计与审计').count(), 0)
    await click(user, '软件中心')
    if (offline) {
      await user.getByText('离线模式下官网不可用').waitFor()
      assert.equal(await user.getByRole('link', { name: '前往官网' }).count(), 0)
      const catalog = await (await user.request.get(origin + '/api/software')).json()
      const item = catalog.items.find((x) => x.website)
      const denied = await user.request.get(
        origin + '/api/software/' + item.id + '/download?revision=' + item.revision,
        { maxRedirects: 0 },
      )
      assert.equal(denied.status(), 403)
    } else {
      const link = user.getByRole('link', { name: '前往官网' })
      assert.match(await link.getAttribute('rel'), /noopener/)
      const redirected = user.context().waitForEvent('request', {
        predicate: (request) => request.url() === 'https://office.example.org/product',
        timeout: 6000,
      })
      const opened = user.context().waitForEvent('page', { timeout: 6000 })
      await link.click()
      const [target, outgoing] = await Promise.all([opened, redirected])
      const redirect = await outgoing.redirectedFrom().response()
      assert.equal(redirect.status(), 303)
      assert.match(await redirect.headerValue('referrer-policy'), /^no-referrer(,\s*no-referrer)*$/)
      const sent = await outgoing.allHeaders()
      for (const key of ['cookie', 'authorization', 'x-csrf-token', 'referer'])
        assert.equal(sent[key], undefined)
      await target.close()
    }
    await user.getByLabel('搜索软件').fill('整理')
    await user.getByText(/内部试用/).waitFor()
    const software = await checkDownload(user)
    const data = await (await user.request.get(origin + '/api/software')).json()
    const id = data.items.find((row) => row.asset_id).asset_id.replaceAll('-', '')
    const direct = await user.request.get(origin + '/_library/' + id)
    assert(!direct.ok() || !(await direct.body()).equals(payload))
    await click(admin.locator('.resource').filter({ hasText: '文档整理助手' }), '停用')
    await submit(admin)
    assert.equal((await user.request.get(software)).status(), 404)
    await click(user, '工具分享')
    await click(user, '提交分享')
    await dialog(user).getByLabel('分享名称').fill('会议纪要模板')
    await dialog(user).getByLabel('使用说明').fill('用于记录议题、决议和后续安排。')
    await dialog(user).locator('input[type=file]').setInputFiles(file)
    await submit(user)
    await user.locator('.resource').getByText('待审核').waitFor()
    await click(admin, '工具分享')
    await click(admin, '驳回')
    await dialog(admin).getByLabel('驳回原因').fill('请补充使用示例')
    await submit(admin)
    await click(user, '刷新列表')
    await user.getByText(/请补充使用示例/).waitFor()
    await click(user, '更新分享')
    await dialog(user).locator('input[type=file]').setInputFiles(file)
    await submit(user)
    await click(admin, '刷新列表')
    await click(admin, '通过审核')
    await submit(admin)
    await click(user, '刷新列表')
    await user.locator('.resource').getByText('已发布').waitFor()
    await user.getByLabel('主题').selectOption('dark')
    await shot(user, 'sharing')
    const sharing = await checkDownload(user)
    await click(admin, '下架')
    await submit(admin)
    assert.equal((await user.request.get(sharing)).status(), 404)
    await click(admin, '统计与审计')
    await admin.locator('.reports table tbody tr').first().waitFor()
    await admin.locator('.reports select').selectOption('excel-split')
    await admin.waitForFunction(() => document.querySelectorAll('.reports tbody tr').length === 1)
    await shot(admin, 'reports')
    await admin.setViewportSize({ width: 390, height: 844 })
    await shot(admin, 'reports-mobile')
    await admin.setViewportSize({ width: 1330, height: 850 })
    await click(admin, '操作审计')
    await admin.locator('.record').filter({ hasText: '下架分享' }).first().waitFor()
    assert(!(await admin.locator('.reports').innerText()).includes('请补充使用示例'))
    await click(admin, '下载记录')
    await admin.locator('.record').filter({ hasText: '下载附件' }).first().waitFor()
    assert(!(await admin.locator('.reports').innerText()).includes('private-source'))
    await toggle(admin, false)
    for (const p of [
      '/api/software',
      '/api/sharing',
      new URL(software).pathname + new URL(software).search,
      new URL(sharing).pathname + new URL(sharing).search,
    ]) {
      assert.equal((await user.request.get(origin + p)).status(), 403)
    }
    assert.deepEqual(errors, [])
    console.log('W07 software, sharing, reviews, quarantine, downloads, reports and switches passed')
  } finally {
    await browser.close()
  }
}
main().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
