import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const cli = fileURLToPath(new URL('../build/cache.mjs', import.meta.url))

test('verify a minimal cache offline and fail closed on modified input', t => {
  const cwd = mkdtempSync(join(tmpdir(), 'biz-oss-ui-'))
  t.after(() => rmSync(cwd, { recursive: true, force: true }))
  const run = (...args) => spawnSync(process.execPath, [cli, ...args], { cwd, encoding: 'utf8' })
  const data = Buffer.from('sample')
  const hash = createHash('sha512').update(data).digest()
  const h = hash.toString('hex')
  const path = join('_cacache', 'content-v2', 'sha512', h.slice(0, 2), h.slice(2, 4), h.slice(4))
  const pkg = { integrity: 'sha512-' + hash.toString('base64'), resolved: 'https://registry.npmjs.org/demo/-/demo-1.tgz' }
  const lock = { lockfileVersion: 3, packages: {
    'node_modules/demo': pkg,
    'node_modules/other': { os: ['darwin'], optional: true },
  } }
  const save = () => writeFileSync(join(cwd, 'package-lock.json'), JSON.stringify(lock))
  save()
  mkdirSync(dirname(join(cwd, 'seed', path)), { recursive: true })
  writeFileSync(join(cwd, 'seed', path), data)
  assert.equal(run('fetch', 'output', 'seed').status, 0)
  const verify = () => run('verify', 'output')
  assert.equal(verify().status, 0)
  const extra = join(cwd, 'output', 'extra')
  writeFileSync(extra, 'extra')
  assert.match(verify().stderr, /Unexpected cache entry/)
  rmSync(extra)
  writeFileSync(join(cwd, 'output', path), 'changed')
  assert.match(verify().stderr, /SHA-512 mismatch/)
  rmSync(join(cwd, 'output', path))
  assert.match(verify().stderr, /ENOENT/)
  pkg.resolved = 'https://example.org/demo.tgz'
  save()
  assert.match(verify().stderr, /Unpinned/)
})
