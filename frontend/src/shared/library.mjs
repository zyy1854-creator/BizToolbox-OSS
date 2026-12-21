export const states = { pending: '待审核', published: '已发布', rejected: '已驳回', removed: '已下架' }
export function releaseFields(row) {
  const { name, category_id, version, description, license_note, enabled, asset_id, website, revision } = row
  return { name, category_id, version, description, license_note, enabled, asset_id, website, revision }
}
export function visible(rows, search, category, status, uid) {
  const q = search.trim().toLowerCase()
  return rows.filter(
    (r) =>
      r.name.toLowerCase().includes(q) &&
      (!category || r.category_id === category) &&
      (!status || (status === 'mine' ? r.author_id === uid : r.state === status)),
  )
}
export function upload(site, module, file, expected, onProgress, signal) {
  if (!file.size || file.size > site.config.max_upload_mb * 1048576) throw Error('附件为空或超过上传上限')
  const ext = file.name.match(/\.([a-z0-9]{1,12})$/i)?.[1] || 'bin'
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/' + module + '/uploads')
    xhr.responseType = 'json'
    xhr.timeout = 605000
    xhr.setRequestHeader('X-CSRF-Token', site.csrf)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.setRequestHeader('X-File-Ext', ext)
    if (expected) xhr.setRequestHeader('X-Content-SHA256', expected)
    xhr.upload.onprogress = (e) => onProgress(Math.floor((e.loaded / file.size) * 100))
    xhr.onerror = xhr.ontimeout = () => reject(Error('上传中断，请稍后重试'))
    xhr.onabort = () => reject(Error('上传已取消'))
    xhr.onload = () => {
      if (xhr.status === 401) site.clear()
      if (xhr.status === 201) resolve(xhr.response.id)
      else reject(Error(xhr.response?.detail || '上传失败，请检查文件和权限'))
    }
    signal.addEventListener('abort', () => xhr.abort(), { once: true })
    xhr.send(file)
  })
}
