import { test } from 'node:test'
import assert from 'node:assert/strict'
import { environmentCredit, supplementNotices } from '../build/third-party.mjs'

const sdk = { name: 'dingtalk-jsapi', version: '3.2.9', license: 'MIT', author: 'junlong.hjl' }
const heading = '## dingtalk-jsapi - 3.2.9 (MIT)\n\n'

test('supplement only the known empty SDK entry and preserve supplied notices', () => {
  const next = '## other - 1 (MIT)\n\nUpstream text\n'
  const output = supplementNotices(heading + next, sdk)
  assert.match(output, /junlong\.hjl/)
  assert.match(output, /dingtalk-javascript-env.*README\.md:\nCopyright \(c\) 2017 钉钉开放平台团队/)
  assert.match(output, /Permission is hereby granted/)
  assert.ok(output.endsWith(next))
  assert.equal(supplementNotices(output, sdk), output)
  assert.throws(() => supplementNotices(heading, { ...sdk, version: '4' }))
  assert.throws(() => supplementNotices('## unknown - 1 (MIT)\n\n', sdk))
})

test('require the reviewed MIT attribution of the nested environment module', () => {
  assert.throws(() => environmentCredit('# MIT License\n\nCopyright (c) other'))
  assert.throws(() => environmentCredit('Copyright (c) 2017 钉钉开放平台团队'))
})

test('retain module header credits alongside the unmodified package licenses', () => {
  const body = '## @vue/runtime-dom - 3.5.47 (MIT)\n\nOriginal\n## pinia - 3.0.4 (MIT)\n\nOriginal\n'
  const result = supplementNotices('# Licenses\n\n' + body, sdk)
  assert.match(result, /Yuxi \(Evan\) You and Vue contributors/)
  assert.match(result, /2025 Eduardo San Martin Morote/)
  assert.ok(result.endsWith(body))
  assert.equal(supplementNotices(result, sdk), result)
})
