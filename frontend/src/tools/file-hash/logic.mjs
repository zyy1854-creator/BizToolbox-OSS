export async function run({ file, expected = '' }) {
  if (!file) throw Error('请选择文件')
  if (file.size > 64 * 1024 ** 2) throw Error('文件超过 64 MB')
  const check = expected.trim().toLowerCase()
  if (check && !/^[a-f0-9]{64}$/.test(check)) throw Error('请输入 64 位十六进制摘要')
  const bytes = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  const digest = Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('')
  return digest + (check ? (check === digest ? '\n校验一致' : '\n校验不一致') : '')
}
