export function checkPixels(width, height, limit = 24000000) {
  if (
    !Number.isInteger(width) ||
    !Number.isInteger(height) ||
    Math.min(width, height) < 1 ||
    Math.max(width, height) > 16384 ||
    width * height > limit
  )
    throw Error('图片尺寸无效或超过 2400 万像素、单边 16384 像素限制')
}
export function dimensions(w, h, width) {
  checkPixels(w, h)
  const result = width === 0 ? [w, h] : [width, Math.max(1, Math.round((width * h) / w))]
  checkPixels(...result)
  return result
}
export function inspect(buffer) {
  const v = new DataView(buffer)
  if (v.byteLength >= 24 && v.getUint32(0) === 0x89504e47 && v.getUint32(4) === 0x0d0a1a0a)
    return checkPixels(v.getUint32(16), v.getUint32(20))
  if (v.byteLength >= 30 && v.getUint32(0) === 0x52494646 && v.getUint32(8) === 0x57454250) {
    const kind = v.getUint32(12)
    if (kind === 0x56503858)
      return checkPixels(1 + (v.getUint32(24, true) & 0xffffff), 1 + (v.getUint32(26, true) >>> 8))
    if (kind === 0x5650384c) {
      const n = v.getUint32(21, true)
      return checkPixels(1 + (n & 16383), 1 + ((n >>> 14) & 16383))
    }
    if (kind === 0x56503820) return checkPixels(v.getUint16(26, true) & 16383, v.getUint16(28, true) & 16383)
  }
  if (v.byteLength >= 12 && v.getUint16(0) === 0xffd8) {
    let i = 2
    while (i + 9 < v.byteLength && v.getUint8(i) === 255) {
      const marker = v.getUint8(i + 1)
      if (marker === 255) {
        i++
        continue
      }
      if ([192, 193, 194].includes(marker)) return checkPixels(v.getUint16(i + 7), v.getUint16(i + 5))
      i += 2 + v.getUint16(i + 2)
    }
  }
  throw Error('图片损坏或格式不支持')
}
export function linkFor(value) {
  try {
    const url = new URL(value)
    if (
      ['http:', 'https:'].includes(url.protocol) &&
      !url.username &&
      !url.password &&
      url.hostname !== location.hostname
    )
      return url
  } catch {}
  return null
}
