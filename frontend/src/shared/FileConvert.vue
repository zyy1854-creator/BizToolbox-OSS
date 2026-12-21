<script setup>
import { inject, computed, onUnmounted, ref } from 'vue'
import { UploadFilled, Top, Bottom, Close } from '@element-plus/icons-vue'
import { useSite } from './store'
import { validateFiles, extension, mime, reorder } from './uploads.mjs'
const props = defineProps({ tool: Object, options: Object, images: Function })
const engines = inject('workerEngines', null)
const unavailable = props.tool.id === 'word-to-pdf' && !engines?.office
const noOcr = props.tool.id === 'pdf-to-word' && !engines?.ocr
const params = ref({})
function defaults() {
  params.value = Object.fromEntries(
    props.options.fields.map(([key, , value]) => [key, Array.isArray(value) ? value[0] : value]),
  )
}
defaults()
function validate(files, limit, submit = true) {
  return props.images ? props.images(files, limit) : validateFiles(files, limit, props.options, submit)
}

const site = useSite()
const emit = defineEmits(['submitted'])
const rows = ref([]),
  error = ref(''),
  busy = ref(false),
  uploading = ref(false),
  progress = ref(0)
const dropping = ref(false),
  dragged = ref(null),
  picker = ref(null)
const limit = computed(() => Math.min(site.config.max_upload_mb, 200))
let current = null,
  disposed = false,
  aborted = false
function add(files) {
  if (unavailable || busy.value || !files.length) return
  error.value = ''
  try {
    validate([...rows.value.map((r) => r.file), ...files], limit.value, false)
    for (const file of files) rows.value.push({ file, src: URL.createObjectURL(file) })
  } catch (e) {
    error.value = e.message
  }
}
function pick(event) {
  add(event.target.files)
  event.target.value = ''
}
function dropFiles(event) {
  dropping.value = false
  add(event.dataTransfer.files)
}
function remove(index) {
  const [row] = rows.value.splice(index, 1)
  URL.revokeObjectURL(row.src)
  error.value = ''
}
function clear() {
  defaults()
  error.value = ''
  while (rows.value.length) remove(0)
}
function abort() {
  aborted = true
  current?.abort()
}
onUnmounted(() => {
  disposed = true
  abort()
  clear()
})
function drop(event, index) {
  if (busy.value) return
  if (event.dataTransfer.files.length) add(event.dataTransfer.files)
  else reorder(rows.value, dragged.value, index)
  dragged.value = null
}
function upload(file, offset, total) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    current = xhr
    xhr.open('POST', '/api/files')
    xhr.timeout = 185000
    xhr.responseType = 'json'
    xhr.setRequestHeader('X-CSRF-Token', site.csrf)
    xhr.setRequestHeader('X-File-Ext', file.name.split('.').pop().toLowerCase())
    xhr.setRequestHeader('X-Processor', props.tool.id)
    xhr.setRequestHeader('Content-Type', props.images ? file.type : mime[extension(file)])
    xhr.upload.onprogress = (e) => {
      progress.value = Math.floor(((offset + e.loaded) * 100) / total)
    }
    xhr.onabort = () => reject(Error('已停止上传'))
    xhr.onerror = xhr.ontimeout = () => reject(Error('上传中断，请检查网络后重试'))
    xhr.onload = () => {
      if (xhr.status === 401) site.clear()
      if (xhr.status === 201) resolve(xhr.response.id)
      else reject(Error(xhr.response?.detail || '上传失败，请检查文件大小和格式'))
    }
    xhr.send(file)
  })
}
async function submit() {
  if (busy.value || unavailable) return
  const files = []
  let committed = false
  try {
    const originals = rows.value.map((r) => r.file)
    const total = validate(originals, limit.value)
    busy.value = uploading.value = true
    aborted = false
    error.value = ''
    progress.value = 0
    let offset = 0
    for (const file of originals) {
      if (aborted) throw Error('已停止上传')
      files.push(await upload(file, offset, total))
      offset += file.size
    }
    if (aborted) throw Error('已停止上传')
    uploading.value = false
    const body = { processor: props.tool.id, params: params.value, request_id: crypto.randomUUID(), files }
    try {
      await site.api('/jobs', 'POST', body)
    } catch (e) {
      if (e.status && e.status < 500) throw e
      await site.api('/jobs', 'POST', body)
    }
    committed = true
    if (!disposed) emit('submitted')
  } catch (e) {
    error.value = e.status || !(e instanceof TypeError) ? e.message : '未能确认任务状态，请先查看“我的任务”'
  } finally {
    if (!committed) await Promise.allSettled(files.map((id) => site.api('/files/' + id, 'DELETE', {})))
    busy.value = uploading.value = false
    current = null
  }
}
</script>
<template>
  <section class="card pdf-upload">
    <p v-if="unavailable" role="alert">
      {{
        engines
          ? '当前转换进程未安装 LibreOffice 或字体工具，请联系管理员。'
          : '暂未收到转换进程的能力信息，请稍后刷新。'
      }}
    </p>
    <input
      hidden
      type="file"
      :multiple="options.max > 1"
      :accept="images ? 'image/png,image/jpeg' : options.types.map((t) => '.' + t).join(',')"
      ref="picker"
      :disabled="busy"
      :aria-label="images ? '选择图片文件' : '选择文件'"
      @change="pick"
    />
    <button
      class="drop-area"
      :class="{ dropping }"
      :disabled="busy || unavailable"
      @click="picker.click()"
      @dragover.prevent="dropping = true"
      @dragleave="dropping = false"
      @drop.prevent="dropFiles"
    >
      <UploadFilled /><template v-if="images"
        ><b>{{ rows.length ? '继续添加图片' : '选择图片或拖到这里' }}</b>
        <small>PNG / JPEG · 单张不超过 {{ limit }} MB · 最多 30 张，共 200 MB</small></template
      ><template v-else
        ><b>{{ options.types.join(' / ').toUpperCase() }} · 选择文件或拖到这里</b
        ><small>单文件不超过 {{ limit }} MB · 最多 {{ options.max }} 份，合计 200 MB</small></template
      >
    </button>
    <div class="row queue-title">
      <h2>
        {{ images ? '页面顺序' : '文件顺序' }} <small>{{ rows.length }} {{ images ? '张' : '份' }}</small>
      </h2>
      <button v-if="rows.length || !images" :disabled="busy" @click="clear">清空</button>
    </div>
    <p class="muted" v-if="images && !rows.length">
      每张图片生成一页。添加后可拖动排序，手机上可用上下箭头调整。
    </p>
    <ol class="images">
      <li
        v-for="(row, i) in rows"
        :key="row.src"
        :draggable="!busy"
        @dragstart="dragged = i"
        @dragend="dragged = null"
        @dragover.prevent
        @drop.prevent="drop($event, i)"
      >
        <span>{{ i + 1 }}</span><img v-if="images" :src="row.src" alt="" draggable="false" /><span v-else>{{
          extension(row.file)
        }}</span>
        <div>
          <b>{{ row.file.name }}</b><small>{{ Math.ceil(row.file.size / 1024) }} KB</small>
        </div>
        <button
          :disabled="!i || busy"
          :aria-label="'上移第' + (i + 1) + (images ? '页' : '份')"
          @click="reorder(rows, i, i - 1)"
        >
          <Top />
        </button>
        <button
          :disabled="i === rows.length - 1 || busy"
          :aria-label="'下移第' + (i + 1) + (images ? '页' : '份')"
          @click="reorder(rows, i, i + 1)"
        >
          <Bottom />
        </button>
        <button :disabled="busy" :aria-label="'移除第' + (i + 1) + (images ? '页' : '份')" @click="remove(i)">
          <Close />
        </button>
      </li>
    </ol>
    <template v-if="!images">
      <p>{{ tool.description }}</p>
      <small>{{
        tool.category === '表格'
          ? '转换以数据值为主，不保留样式。请先将公式粘贴为值，单表最多 5 万行数据。'
          : tool.id === 'word-to-pdf'
            ? '复杂排版可能失真。请先移除外部链接、动态域与嵌入对象，输出最多 100 页。'
            : tool.id === 'pdf-to-word'
              ? '未启用识别时，扫描件以图片保留。复杂排版可能失真，请核对结果。'
              : '暂不支持加密 PDF，最多 100 页。'
      }}</small>
      <label
        v-for="[key, name, value] in options.fields"
        :key="key"
        :class="{ checkbox: typeof value === 'boolean' }"
      >
        {{ name }}
        <select class="field" :disabled="busy" v-if="Array.isArray(value)" v-model="params[key]">
          <option v-for="v in value" :value="v" :key="v">
            {{ v === 'all' ? '全部工作表' : v === 'first' ? '仅首张工作表' : v + '°' }}
          </option>
        </select>
        <input
          v-else-if="typeof value === 'boolean'"
          type="checkbox"
          :disabled="busy || noOcr"
          v-model="params[key]"
        />
        <input v-else v-model="params[key]" :disabled="busy" maxlength="512" autocomplete="off" />
      </label>
      <p v-if="noOcr" class="muted">
        {{ engines ? '未安装本地 OCR，仍可提取文字和图片。' : '暂未收到 OCR 能力信息，可稍后刷新。' }}
      </p>
    </template>
    <p class="muted">
      点击转换后上传到内网服务器。任务结束 {{ site.config.retention_minutes }} 分钟后文件到期，可提前删除。
    </p>
    <p role="alert" v-if="error">{{ error }}</p>
    <div class="actions">
      <button class="primary" :disabled="unavailable || busy || !rows.length" @click="submit">
        {{
          busy ? (uploading ? '上传中 ' + progress + '%' : '正在提交') : images ? '转换为 PDF' : '提交转换'
        }}
      </button>
      <button v-if="uploading" @click="abort">停止上传</button>
    </div>
  </section>
</template>
