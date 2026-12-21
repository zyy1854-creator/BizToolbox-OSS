export function run({ text }) {
  return Array.from(new Set(text.split(/\r\n?|\n/))).join('\n')
}
