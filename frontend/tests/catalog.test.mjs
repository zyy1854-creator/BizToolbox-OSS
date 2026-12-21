import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cpSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { discover, check, root } from '../build/catalog.mjs'

test('公共工具清单版本、未知字段与 ID', () => {
  const [sample] = discover()
  for (const data of [
    { id: '../other' },
    { apiVersion: 2 },
    { version: '1.a' },
    { command: 'run' },
    { processing: 'external' },
    { name: ' ' },
    { aliases: ['a', 'a'] },
  ]) {
    assert.throws(() => check({ ...sample, ...data }))
  }
})
test('只扫描公共目录，新增插件、重复 ID 和目录不一致', () => {
  const work = mkdtempSync(join(tmpdir(), 'biz-w02-'))
  try {
    const dir = join(work, 'public')
    const source = join(root, 'json-formatter')
    cpSync(source, join(dir, 'json-formatter'), { recursive: true })
    cpSync(source, join(work, 'private'), { recursive: true })
    assert.equal(discover(dir).length, 1)
    const copy = join(dir, 'sample')
    cpSync(source, copy, { recursive: true })
    assert.throws(() => discover(dir), /重复 ID/)
    const data = discover().find((t) => t.id === 'json-formatter')
    const change = (id) => writeFileSync(join(copy, 'manifest.json'), JSON.stringify({ ...data, id }))
    change('other')
    assert.throws(() => discover(dir), /目录名/)
    change('sample')
    assert.equal(discover(dir).length, 2)
  } finally {
    rmSync(work, { recursive: true, force: true })
  }
})
