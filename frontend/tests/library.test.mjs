import test from 'node:test'
import assert from 'node:assert/strict'
import { visible, releaseFields } from '../src/shared/library.mjs'
import { rate, totals } from '../src/shared/report.mjs'
test('名称、分类、状态和作者筛选', () => {
  const rows = [
    { name: 'OpenTest', category_id: 1, state: 'pending', author_id: 2 },
    { name: '测试', category_id: 2, state: 'published', author_id: 3 },
  ]
  assert.deepEqual(visible(rows, 'pEn', 1, '', 2), [rows[0]])
  assert.deepEqual(visible(rows, '', '', 'mine', 3), [rows[1]])
  assert.deepEqual(visible(rows, '', '', 'pending', 3), [rows[0]])
  assert.equal(visible(rows, '测', 1, '', 3).length, 0)
  assert.ok(!('sha256' in releaseFields({ sha256: 'x' })))
})
test('使用量与任务分母分离，取消和队列单列', () => {
  const base = { uses: 0, succeeded: 0, failed: 0, cancelled: 0, queued: 0, running: 0 }
  assert.equal(rate(base), '—')
  const all = totals([
    { ...base, uses: 23 },
    { ...base, uses: 3, succeeded: 3, failed: 1, cancelled: 5, queued: 9 },
  ])
  assert.equal(rate(all), '75.0%')
  assert.equal(all.uses, 26)
  assert.equal(all.cancelled, 5)
})
