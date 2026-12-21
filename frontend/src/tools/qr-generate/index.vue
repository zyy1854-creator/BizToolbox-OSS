<script setup>
import { ref } from 'vue'
import { matrix } from './logic.mjs'
import { downloadPNG } from '../../shared/actions'
const emit = defineEmits(['used'])
const input = ref(''),
  error = ref(''),
  canvas = ref(null),
  ready = ref(false)
function clear() {
  ready.value = false
  error.value = ''
  canvas.value.width = 0
}
function generate() {
  clear()
  try {
    const rows = matrix(input.value)
    const size = Math.max(4, Math.floor(768 / rows.length))
    const el = canvas.value
    el.width = el.height = rows.length * size
    const ctx = el.getContext('2d')
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, el.width, el.height)
    ctx.fillStyle = '#000'
    rows.forEach((row, y) =>
      row.forEach((dark, x) => {
        if (dark) ctx.fillRect(x * size, y * size, size, size)
      }),
    )
    ready.value = true
    emit('used')
  } catch (e) {
    error.value = e.message
  }
}
function clearAll() {
  input.value = ''
  clear()
}
</script>
<template>
  <section class="card">
    <div class="edit-grid">
      <div>
        <h2>文字或链接</h2>
        <textarea
          aria-label="二维码内容"
          v-model="input"
          @input="clear"
          spellcheck="false"
          autocomplete="off"
          @keydown.ctrl.enter.prevent="generate"
          placeholder="输入文字或粘贴链接，不会自动打开"
        ></textarea>
      </div>
      <div class="qr-view">
        <canvas ref="canvas" aria-label="二维码图片" v-show="ready"></canvas>
        <p class="muted" v-if="!ready">生成后可预览并下载 PNG</p>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="actions">
      <button class="primary" @click="generate">生成二维码</button
      ><button class="secondary" :disabled="!ready" @click="downloadPNG(canvas)">下载 PNG</button
      ><button @click="clearAll">清空</button>
    </div>
  </section>
</template>
