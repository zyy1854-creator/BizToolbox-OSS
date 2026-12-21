import { readFileSync } from 'node:fs'

const permission = readFileSync(new URL('./mit-permission.txt', import.meta.url), 'utf8').replaceAll('\r\n', '\n').trim()
const installed = (path) => readFileSync(new URL('../node_modules/' + path, import.meta.url), 'utf8')
const component = 'lib/packages/dingtalk-javascript-env/README.md'
const credit = 'Copyright (c) 2017 钉钉开放平台团队'

export function environmentCredit(readme) {
  const lines = readme.replaceAll('\r\n', '\n').trimEnd()
  if (!lines.endsWith('# MIT License\n\n' + credit)) {
    throw new Error('Review the bundled DingTalk environment notice')
  }
  return ['Bundled dingtalk-javascript-env (MIT), ' + component + ':', credit].join('\n')
}

export function supplementNotices(inventory, sdk) {
  const blocks = inventory.split(/(?=^## )/m)
  if (blocks[0].startsWith('## ')) blocks.unshift('')
  // These module headers have different attribution from the root LICENSE files.
  for (const [name, path] of [
    ['@vue/runtime-dom', '@vue/runtime-dom/dist/runtime-dom.esm-bundler.js'],
    ['pinia', 'pinia/dist/pinia.mjs'],
  ]) {
    if (!inventory.includes('## ' + name + ' - ')) continue
    const header = installed(path).slice(0, 320).match(/\* (\(c\) [^\r\n]+)\r?\n\s*\* @license MIT/)
    if (!header) throw new Error('Review module attribution for ' + name)
    const creditLine = name + ' (MIT) ' + header[1]
    if (!blocks[0].includes(creditLine)) blocks[0] += creditLine + '\n\n'
  }
  for (const [index, block] of blocks.entries()) {
    if (!block.startsWith('## ')) continue
    const [heading, ...body] = block.split('\n')
    if (body.join('\n').trim()) continue
    if (
      heading.trim() !== '## dingtalk-jsapi - 3.2.9 (MIT)' ||
      sdk.name !== 'dingtalk-jsapi' ||
      sdk.version !== '3.2.9' ||
      sdk.license !== 'MIT' ||
      sdk.author !== 'junlong.hjl'
    ) {
      throw new Error('Missing license text for ' + heading)
    }
    blocks[index] = [
      heading,
      '',
      'Source: https://www.npmjs.com/package/dingtalk-jsapi/v/3.2.9',
      'Author listed in the npm package: ' + sdk.author,
      'The package declares MIT. No package-wide copyright notice was found.',
      environmentCredit(installed('dingtalk-jsapi/' + component)),
      'The standard MIT permission and warranty terms are reproduced below.',
      '',
      permission,
      '',
      '',
    ].join('\n')
  }
  return blocks.join('')
}
