const groups = {
  upper: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
  lower: 'abcdefghijklmnopqrstuvwxyz',
  digit: '0123456789',
  special: '!@#$%^&*()-_=+?',
}
function random(n) {
  const b = new Uint8Array(1)
  do {
    crypto.getRandomValues(b)
  } while (b[0] >= 256 - (256 % n))
  return b[0] % n
}
function pick(s) {
  return s[random(s.length)]
}
export function run(values) {
  const n = values.length
  if (!Number.isInteger(n) || n < 8 || n > 64) throw Error('长度应为 8 至 64 的整数')
  const selected = Object.keys(groups)
    .filter((k) => values[k])
    .map((k) => groups[k])
  if (!selected.length) throw Error('请至少选择一组字符')
  const password = selected.map(pick)
  while (password.length < n) password.push(pick(selected.join('')))
  for (let i = n - 1; i > 0; i--) {
    const j = random(i + 1)
    ;[password[i], password[j]] = [password[j], password[i]]
  }
  return password.join('')
}
