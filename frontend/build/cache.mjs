// Store only the tarballs identified by package-lock, never the user's npm logs or index.
import { createHash } from 'node:crypto'
import { lstatSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'

function allowed(values, target) {
  return !values || (!values.includes('!' + target) &&
    (values.includes(target) || values.every(item => item.startsWith('!'))))
}

function packages(lock) {
  if (lock.lockfileVersion !== 3) throw new Error('Expected lockfile v3')
  const blobs = new Map()
  for (const [name, pkg] of Object.entries(lock.packages)) {
    if (!name) continue
    if (!allowed(pkg.cpu, 'x64') || !['linux', 'win32'].some(os => allowed(pkg.os, os))) {
      if (!pkg.optional) throw new Error('Unsupported required package ' + name)
      continue
    }
    if (!/^sha512-[A-Za-z0-9+/]{86}==$/.test(pkg.integrity) ||
        !/^https:\/\/registry\.npmjs\.org\/[a-zA-Z0-9@_/.-]+\.tgz$/.test(pkg.resolved)) {
      throw new Error('Unpinned package ' + name)
    }
    const hash = Buffer.from(pkg.integrity.slice(7), 'base64').toString('hex')
    const file = join('_cacache', 'content-v2', 'sha512', hash.slice(0, 2), hash.slice(2, 4), hash.slice(4))
    blobs.set(file, { name, ...pkg })
  }
  if (!blobs.size) throw new Error('Empty lockfile')
  return blobs
}

function verify(data, pkg) {
  if ('sha512-' + createHash('sha512').update(data).digest('base64') !== pkg.integrity) {
    throw new Error('SHA-512 mismatch for ' + pkg.resolved)
  }
}

function inspect(root, blobs, folder = '') {
  if (!lstatSync(join(root, folder)).isDirectory()) throw new Error('Expected cache directory')
  for (const entry of readdirSync(join(root, folder), { withFileTypes: true })) {
    const key = join(folder, entry.name)
    if (entry.isDirectory()) inspect(root, blobs, key)
    else if (!entry.isFile() || !blobs.has(key)) throw new Error('Unexpected cache entry ' + key)
  }
}

const [command, root, seed] = process.argv.slice(2)
if (!root || !['fetch', 'verify'].includes(command) || (seed && command !== 'fetch')) {
  throw new Error('Run in frontend: node build/cache.mjs fetch OUTPUT [LOCAL_NPM_CACHE] | verify CACHE')
}
const blobs = packages(JSON.parse(readFileSync('package-lock.json', 'utf8')))
if (command === 'fetch') {
  mkdirSync(root)
  for (const [key, pkg] of blobs) {
    let data
    if (seed) {
      try {
        data = readFileSync(join(seed, key))
      } catch (error) {
        if (error.code !== 'ENOENT') throw error
      }
    }
    if (!data) {
      const response = await fetch(pkg.resolved, { redirect: 'error', signal: AbortSignal.timeout(60000) })
      if (!response.ok) throw new Error(pkg.resolved + ' HTTP ' + response.status)
      data = Buffer.from(await response.arrayBuffer())
    }
    verify(data, pkg)
    mkdirSync(dirname(join(root, key)), { recursive: true })
    writeFileSync(join(root, key), data, { flag: 'wx' })
  }
}
inspect(root, blobs)
for (const [key, pkg] of blobs) verify(readFileSync(join(root, key)), pkg)
console.log('Verified Linux/Windows x64 npm tarballs:', blobs.size)
