export const mime = {
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  xls: 'application/vnd.ms-excel',
}
export function extension(file) {
  return file.name.split('.').pop().toLowerCase()
}
export function validateFiles(files, limit, options, submit = true) {
  if (!files.length || files.length > options.max || (submit && files.length < options.min))
    throw Error(
      '请选择 ' +
        (options.min === options.max ? options.max : options.min + ' 至 ' + options.max) +
        ' 个文件',
    )
  let total = 0
  for (const file of files) {
    if (!file.name.includes('.') || !options.types.includes(extension(file)))
      throw Error('请选择 ' + options.types.join(' / ').toUpperCase() + ' 文件')
    if (!file.size || file.size > limit * 1048576) throw Error('文件为空或超过单文件上限')
    total += file.size
  }
  if (total > 200 * 1048576) throw Error('整批文件不能超过 200 MB')
  return total
}

export function reorder(rows, from, to) {
  if ([from, to].every((i) => Number.isInteger(i) && i >= 0 && i < rows.length)) {
    const [row] = rows.splice(from, 1)
    rows.splice(to, 0, row)
  }
}
