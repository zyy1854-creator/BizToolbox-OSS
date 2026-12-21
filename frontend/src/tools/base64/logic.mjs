export function run({ text, mode }) {
  try {
    if (mode === '解码') {
      const raw = atob(text)
      return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(
        Uint8Array.from(raw, (s) => s.charCodeAt(0)),
      )
    }
    let raw = ''
    for (const b of new TextEncoder().encode(text)) raw += String.fromCharCode(b)
    return btoa(raw)
  } catch {
    throw Error('无法解码，请检查 Base64 和 UTF-8 格式')
  }
}
