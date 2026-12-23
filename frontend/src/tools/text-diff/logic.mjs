export function run({ text, other }) {
  if (!text && !other) throw Error('请至少输入一侧文本')
  const lines = (s) => (s ? s.split(/\r\n?|\n/) : [])
  const a = lines(text),
    b = lines(other),
    stride = b.length + 1
  if ((a.length + 1) * stride > 4000000) throw Error('比较行数过多，请分段比较')
  const lcs = new Uint32Array((a.length + 1) * stride)
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--) {
      const k = i * stride + j
      lcs[k] = a[i] === b[j] ? 1 + lcs[k + stride + 1] : Math.max(lcs[k + 1], lcs[k + stride])
    }
  let i = 0,
    j = 0
  const result = []
  while (i < a.length || j < b.length) {
    const k = i * stride + j
    if (a[i] === b[j]) {
      result.push('  ' + a[i++])
      j++
    } else if (j === b.length || (i < a.length && lcs[k + stride] >= lcs[k + 1])) result.push('- ' + a[i++])
    else result.push('+ ' + b[j++])
  }
  return result.join('\n')
}
