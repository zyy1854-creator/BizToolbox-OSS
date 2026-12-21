// Run in a disposable frontend checkout. Inspect the client and its worker builds.
import { build } from 'vite'
import { writeFileSync } from 'node:fs'

const output = process.argv[2]
if (!output) throw new Error('Expected a new trace file path')
const modules = new Set()
function trace(scope) {
  return {
    name: 'biz-notice-trace-' + scope,
    generateBundle(_, bundle) {
      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== 'chunk') continue
        for (const [id, info] of Object.entries(chunk.modules)) {
          const path = id.replaceAll('\\', '/').split('/node_modules/').at(-1)
          if (path === id.replaceAll('\\', '/') || !info.renderedLength) continue
          modules.add(scope + '/' + path.split('?')[0])
        }
      }
    },
  }
}
await build({ plugins: [trace('client')], worker: { plugins: () => [trace('worker')] } })
writeFileSync(output, JSON.stringify([...modules].sort(), null, 2) + '\n', { flag: 'wx' })
