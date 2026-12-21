<script setup>
import { ref, computed, onUnmounted } from 'vue'
import { dimensions, inspect, linkFor } from './pictures.mjs'
import { copyText } from './actions'
import { useSite } from './store'
const site = useSite()
const props = defineProps({ tool: Object, options: Object })
const emit = defineEmits(['used'])
const mode = props.options.mode
const qr = mode === 'qr'
const picker = ref(),
  width = ref(0),
  quality = ref(78),
  format = ref(mode === 'compress' ? 'webp' : 'png')
const busy = ref(false),
  error = ref(''),
  src = ref(''),
  text = ref(''),
  details = ref('')
const link = computed(() => linkFor(text.value))
let revision = 0,
  cancelDecode
function scan(pixels, width, height) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./qr-worker.mjs', import.meta.url), { type: 'module' })
    const timer = setTimeout(() => finish('', '识别超时，请缩小图片后重试'), 8000)
    function finish(value, reason) {
      clearTimeout(timer)
      worker.terminate()
      cancelDecode = null
      if (reason) reject(Error(reason))
      else resolve(value)
    }
    cancelDecode = () => finish('')
    worker.onmessage = ({ data }) => finish(data)
    worker.onerror = () => finish('', '无法识别，请重试')
    worker.postMessage({ pixels, width, height }, [pixels.buffer])
  })
}
function reset() {
  revision++
  cancelDecode?.()
  busy.value = false
  error.value = ''
  if (src.value) URL.revokeObjectURL(src.value)
  src.value = text.value = details.value = ''
}
function clear() {
  reset()
  width.value = 0
  quality.value = 78
  format.value = mode === 'compress' ? 'webp' : 'png'
  picker.value.value = ''
}
onUnmounted(reset)
async function run() {
  reset()
  const id = revision,
    file = picker.value.files[0]
  let image
  try {
    if (!file || !file.size || file.size > 32 * 1024 ** 2) throw Error('请选择 32 MB 以内的非空图片')
    busy.value = true
    inspect(await file.arrayBuffer())
    if (id !== revision) return
    image = await createImageBitmap(file, { imageOrientation: 'from-image' })
    if (id !== revision) return
    const target = qr
      ? Math.max(1, Math.round(image.width * Math.min(1, 2400 / Math.max(image.width, image.height))))
      : width.value
    const [w, h] = dimensions(image.width, image.height, target)
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext('2d')
    if (format.value === 'jpeg') {
      ctx.fillStyle = 'white'
      ctx.fillRect(0, 0, w, h)
    }
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(image, 0, 0, w, h)
    if (qr) {
      const result = await scan(ctx.getImageData(0, 0, w, h).data, w, h)
      if (id !== revision) return
      if (!result) throw Error('未识别出二维码，请使用更清晰的图片')
      text.value = result
    } else {
      const type = 'image/' + format.value
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, type, quality.value / 100))
      if (id !== revision) return
      if (!blob || blob.type !== type) throw Error('浏览器不支持此输出格式')
      src.value = URL.createObjectURL(blob)
      details.value =
        w +
        ' × ' +
        h +
        ' · ' +
        file.size +
        ' → ' +
        blob.size +
        ' 字节' +
        (mode === 'compress' && blob.size >= file.size ? '（未变小，可调低质量）' : '')
    }
    emit('used')
  } catch (e) {
    if (id === revision) error.value = e instanceof DOMException ? '图片损坏或浏览器不支持' : e.message
  } finally {
    image?.close()
    if (id === revision) busy.value = false
  }
}
function open() {
  if (!site.brand.offline && link.value && confirm('确认打开 ' + link.value.hostname + ' ？'))
    window.open(link.value.href, '_blank', 'noopener,noreferrer')
}
</script>
<template>
  <form class="card" @submit.prevent="run" @input="reset">
    <small>{{ tool.description }}</small>
    <div class="edit-grid">
      <div>
        <label
          >选择图片（PNG / JPEG / WebP）<input
            ref="picker"
            type="file"
            accept="image/png,image/jpeg,image/webp"
        /></label>
        <label v-if="!qr"
          >输出格式<select class="field" v-model="format">
            <option v-if="mode !== 'compress'" value="png">PNG · 保留透明</option>
            <option value="webp">WebP · 保留透明</option>
            <option value="jpeg">JPEG · 白底</option>
          </select></label
        >
        <label v-if="mode === 'resize'"
          >目标宽度（0 表示原始尺寸）<input type="number" min="0" max="16384" v-model.number="width"
        /></label>
        <label v-if="!qr && format !== 'png'"
          >质量 {{ quality }}%<input type="range" min="1" max="100" v-model.number="quality"
        /></label>
        <p role="alert" v-if="error">{{ error }}</p>
        <div class="actions">
          <button class="primary" :disabled="busy">{{ qr ? '识别二维码' : '处理图片' }}</button><button
            type="button"
            @click="clear"
          >
            清空
          </button>
        </div>
      </div>
      <div v-if="src">
        <img :src="src" alt="结果预览" />
        <p>{{ details }}</p>
        <a class="primary" :href="src" :download="'result.' + format">下载图片</a>
      </div>
      <div v-if="text">
        <label>识别结果<textarea readonly :value="text"></textarea></label>
        <div class="actions">
          <button type="button" @click="copyText(text)">复制结果</button
          ><small v-if="link && site.brand.offline">离线模式下无法打开链接</small
          ><button v-else-if="link" type="button" class="secondary" @click="open">
            打开 {{ link.hostname }}
          </button>
        </div>
      </div>
    </div>
  </form>
</template>
<style scoped>
img {
  display: block;
  max-width: 100%;
  max-height: 40vh;
  margin: 16px auto;
}
.actions {
  margin-top: 20px;
  overflow-wrap: anywhere;
}
select {
  font: inherit;
  color: inherit;
}
</style>
