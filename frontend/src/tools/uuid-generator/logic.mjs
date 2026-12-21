export function run({ count }) {
  if (!Number.isInteger(count) || count < 1 || count > 1000) throw Error('数量应为 1 至 1000 的整数')
  return Array.from({ length: count }, () => crypto.randomUUID()).join('\n')
}
