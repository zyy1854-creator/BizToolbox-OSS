import { appendFileSync, readFileSync, writeFileSync } from 'node:fs'
import { supplementNotices } from './build/third-party.mjs'
import { join } from 'node:path'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { catalogPlugin } from './build/catalog.mjs'

const localOnly = process.env.BIZ_LOCAL_AUTH_ONLY === '1'

// Worker-only imports and tree-shaken entry modules can be absent from Vite's inventory.
const bundledLicenses = {
  name: 'biz-bundled-licenses',
  apply: 'build',
  generateBundle(_, bundle) {
    if (!localOnly) return
    for (const file of Object.values(bundle)) {
      if (file.type !== 'chunk') continue
      for (const id of Object.keys(file.modules)) {
        if (/node_modules\/(dingtalk-jsapi|promise-polyfill)\//.test(id.replaceAll('\\', '/'))) {
          throw new Error('Unexpected enterprise SDK module in local-only build: ' + id)
        }
      }
    }
  },
  writeBundle({ dir }) {
    const output = join(dir, 'third-party-licenses.txt')
    for (const pkg of ['jsqr', 'vue']) {
      const read = (name) =>
        readFileSync(new URL('./node_modules/' + pkg + '/' + name, import.meta.url), 'utf8')
      const { version, license } = JSON.parse(read('package.json'))
      const heading = '## ' + pkg + ' - ' + version + ' (' + license + ')'
      if (!readFileSync(output, 'utf8').includes(heading)) {
        appendFileSync(output, '\n' + heading + '\n\n' + read('LICENSE') + '\n')
      }
    }
    const sdk = JSON.parse(readFileSync(new URL('./node_modules/dingtalk-jsapi/package.json', import.meta.url), 'utf8'))
    writeFileSync(output, supplementNotices(readFileSync(output, 'utf8'), sdk))
  },
}

export default defineConfig({
  define: { 'import.meta.env.BIZ_LOCAL_AUTH_ONLY': JSON.stringify(localOnly) },
  publicDir: 'src/boot',
  plugins: [catalogPlugin(), vue(), bundledLicenses],
  build: { license: { fileName: 'third-party-licenses.txt' } },
  server: {
    host: '127.0.0.1',
    strictPort: true,
    port: 18461,
    proxy: { '/api': { target: process.env.BIZ_DEV_API || 'http://127.0.0.1:18462' } },
  },
})
