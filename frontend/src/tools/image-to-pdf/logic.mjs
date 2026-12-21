export function validate(files, limit) {
  if (!files.length || files.length > 30) throw Error('请选择 1 至 30 张图片')
  let total = 0
  for (const f of files) {
    const ext = f.name.split('.').pop().toLowerCase()
    if (!/\.(png|jpe?g)$/i.test(f.name) || f.type !== (ext === 'png' ? 'image/png' : 'image/jpeg'))
      throw Error('请使用 PNG、JPG 或 JPEG 图片')
    if (!f.size || f.size > limit * 1048576) throw Error('图片为空或超过单图上限')
    total += f.size
  }
  if (total > 200 * 1048576) throw Error('整批图片不能超过 200 MB')
  return total
}

export { reorder } from '../../shared/uploads.mjs'
