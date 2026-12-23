<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Document, Refresh, Plus } from '@element-plus/icons-vue'
import { useSite } from '../shared/store'

import { manifests } from 'virtual:tools'
import { mime } from '../shared/uploads.mjs'
const names = new Map(manifests.map((m) => [m.id, m.name]))
const formats = new Map([
  ...Object.entries(mime).map(([k, v]) => [v, k.toUpperCase()]),
  ['application/zip', 'ZIP'],
])
const site = useSite()
defineEmits(['create'])
const hasMore = ref(false)
const rows = ref([]),
  mode = ref(''),
  loading = ref(true),
  error = ref(''),
  busy = ref(''),
  confirm = ref('')
const states = {
  queued: '排队中',
  running: '转换中',
  cancelling: '正在取消',
  succeeded: '已完成',
  cancelled: '已取消',
  failed: '转换失败',
}
const messages = {
  INVALID_DOCUMENT: '文件损坏或无法解析，请检查格式和内容',
  ENCRYPTED: '暂不支持加密 PDF，请先解密',
  PAGE_RANGE: '页码超出范围或起止顺序有误',
  OCR_MISSING: '本地 OCR 组件未安装或模型校验失败，请联系管理员或关闭识别',
  OFFICE_MISSING: '缺少 LibreOffice 或中文字体，请联系管理员',
  SHEET_MISMATCH: '工作表为空或表头不同，请统一表头',
  NO_TEXT: '未识别出文字，请检查扫描清晰度',
  UNSAFE_DOCUMENT: '请移除宏、嵌入对象、外部链接、动态域或公式后重试',
  INVALID_IMAGE: '图片损坏或格式不支持，请检查后重新上传',
  LIMIT: '像素、行数、页数或资源消耗超过限制',
  IO: '临时存储异常，请稍后重试',
  INTERRUPTED: '处理服务停止，请重试',
  PROCESSOR_ERROR: '转换进程异常退出，请重试或联系管理员',
  STORAGE: '磁盘或存储配额不足，请联系管理员',
  TIMEOUT: '转换超时，请减少文件大小或页数',
  LEASE_LOST: '处理进程中断，请重试',
}
const retryIds = new Map()
function local(value) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}
const now = ref(Date.now())
const expired = (row) => row.expired || (!!row.expires_at && Date.parse(row.expires_at) <= now.value)
let channel,
  timer,
  clock,
  disposed = false,
  ticket = 0,
  delay = 2000,
  stream = true
function close() {
  channel?.close()
  channel = null
  clearTimeout(timer)
}
function schedule(ms) {
  clearTimeout(timer)
  timer = setTimeout(() => load(), ms)
}
function track() {
  close()
  const pending = rows.value.filter((row) => !row.finished_at)
  mode.value = ''
  if (!pending.length) return
  if (!stream || !window.EventSource) {
    mode.value = '定时刷新'
    schedule(delay)
    delay = Math.min(delay * 2, 10000)
    return
  }
  mode.value = '实时更新'
  const job = pending[0]
  const events = new EventSource('/api/jobs/' + job.id + '/events')
  channel = events
  events.onmessage = (event) => {
    if (events !== channel) return
    const item = JSON.parse(event.data)
    if (item.seq >= job.seq) Object.assign(job, item)
    if (item.finished_at) load()
  }
  events.addEventListener('revoked', () => load())
  events.onerror = () => {
    if (events !== channel) return
    events.close()
    stream = false
    track()
  }
  // Refresh the remaining jobs and periodically retry a failed stream.
  if (pending.length > 1) schedule(5000)
}
async function load(more = false) {
  const run = ++ticket
  const count = more ? rows.value.length + 50 : Math.max(50, rows.value.length)
  try {
    const items = []
    do {
      const page = await site.api('/jobs' + (items.length ? '?before=' + items.at(-1).id : ''))
      if (disposed || run !== ticket) return
      items.push(...page)
      hasMore.value = page.length === 50
      if (!hasMore.value) break
    } while (items.length < count)
    rows.value = items
    error.value = ''
    if (delay >= 10000) {
      stream = true
      delay = 2000
    }
    track()
  } catch (e) {
    if (!disposed && run === ticket) {
      error.value = e.message || '暂时无法读取任务'
      schedule(5000)
    }
  } finally {
    loading.value = false
  }
}
async function action(row, op) {
  if (busy.value) return
  busy.value = row.id
  const body = {}
  if (op === 'retry') {
    if (!retryIds.has(row.id)) retryIds.set(row.id, crypto.randomUUID())
    body.request_id = retryIds.get(row.id)
  }
  try {
    await site.api('/jobs/' + row.id + '/' + op, op === 'files' ? 'DELETE' : 'POST', body)
    retryIds.delete(row.id)
    confirm.value = ''
    await load()
  } catch (e) {
    ElMessage.error(e.message)
    await load()
  } finally {
    busy.value = ''
  }
}
onMounted(() => {
  load()
  clock = setInterval(() => {
    now.value = Date.now()
  }, 1000)
})
onUnmounted(() => {
  disposed = true
  close()
  clearInterval(clock)
})
</script>
<template>
  <div class="row heading">
    <div class="actions">
      <button class="primary" @click="$emit('create')"><Plus />图片转 PDF</button
      ><button class="secondary" @click="load()"><Refresh />刷新</button>
    </div>
    <small aria-live="polite">{{ mode }}</small>
  </div>
  <p role="alert" v-if="error">{{ error }}</p>
  <section class="card empty" v-else-if="!rows.length">
    <Document />
    <h2>{{ loading ? '正在读取任务' : '还没有文件任务' }}</h2>
  </section>
  <article v-for="row in rows" :key="row.id" class="card job">
    <div class="row">
      <h2>
        {{ names.get(row.processor) || row.processor }} <small>{{ row.pages }} 份输入</small>
      </h2>
      <span class="badge" :class="{ warn: row.state === 'failed' || row.deleted_at || expired(row) }">{{
        row.deleted_at ? '文件已删除' : expired(row) ? '文件已到期' : states[row.state]
      }}</span>
    </div>
    <p class="muted">
      #{{ row.id.slice(0, 8) }} · {{ local(row.created_at) }} 提交
      <span v-if="row.parent_id"> · 重试自 #{{ row.parent_id.slice(0, 8) }}</span>
    </p>
    <div v-if="row.state === 'running'" class="actions">
      <progress :value="row.progress" max="100"></progress>{{ row.progress }}%
    </div>
    <small v-if="row.unchanged">压缩后未变小，已保留原文件。</small>
    <small v-if="row.error_code">{{ messages[row.error_code] || '处理失败' }}</small>
    <template v-if="!row.deleted_at && !expired(row)">
      <small v-if="row.expires_at">{{ local(row.expires_at) }} 到期</small>
      <div class="actions" v-if="confirm === row.id">
        <span>删除本任务的输入和结果？</span
        ><button class="danger" @click="action(row, 'files')">确认删除</button
        ><button @click="confirm = ''">保留</button>
      </div>
      <div v-else class="actions">
        <a v-if="row.state === 'succeeded'" :href="'/api/jobs/' + row.id + '/result'" download class="primary"
          >下载 {{ formats.get(row.result_type) || '结果' }}</a
        >
        <button
          v-if="['failed', 'cancelled'].includes(row.state)"
          :disabled="!!busy"
          class="secondary"
          @click="action(row, 'retry')"
        >
          重试
        </button>
        <button
          v-if="['queued', 'running'].includes(row.state)"
          :disabled="!!busy"
          @click="action(row, 'cancel')"
        >
          取消任务
        </button>
        <button v-if="row.finished_at" class="danger" @click="confirm = row.id">删除文件</button>
      </div>
    </template>
  </article>
  <button v-if="hasMore" @click="load(true)">加载更多</button>
</template>
