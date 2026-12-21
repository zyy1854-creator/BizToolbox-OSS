<script setup>
import { ref, shallowRef } from 'vue'
import { formatJSON } from './logic.mjs'
import { copyText } from '../../shared/actions'
import Branch from './Branch.vue'
const emit = defineEmits(['used'])
const input = ref(''),
  result = ref(''),
  error = ref(''),
  tree = shallowRef(null),
  preview = ref(false)
function reset() {
  result.value = error.value = ''
  tree.value = null
  preview.value = false
}
function run(pretty) {
  reset()
  try {
    const data = formatJSON(input.value, pretty)
    result.value = data.result
    tree.value = data.tree
    emit('used')
  } catch (e) {
    error.value = e.message
  }
}
function clearAll() {
  input.value = ''
  reset()
}
</script>
<template>
  <section class="card">
    <div class="edit-grid">
      <div>
        <h2>输入</h2>
        <textarea
          v-model="input"
          aria-label="JSON 输入"
          placeholder="在这里粘贴 JSON 内容"
          spellcheck="false"
          autocomplete="off"
          @input="reset"
          @keydown.ctrl.enter.prevent="run(true)"
        ></textarea>
      </div>
      <div>
        <div class="row">
          <h2>结果</h2>
          <button class="tiny" v-if="tree" @click="preview = !preview">
            {{ preview ? '查看文本' : '树形预览' }}
          </button>
        </div>
        <div class="tree" v-if="preview"><Branch :item="tree" root /></div>
        <textarea
          v-else
          readonly
          aria-label="JSON 结果"
          :value="result"
          placeholder="处理后的内容会显示在这里"
          spellcheck="false"
        ></textarea>
        <small v-if="result && !tree">超过 2,000 个节点，仅展示文本。</small>
      </div>
    </div>
    <p role="alert" v-if="error">{{ error }}</p>
    <div class="actions">
      <button class="primary" @click="run(true)">格式化</button
      ><button class="secondary" @click="run(false)">压缩</button>
      <button @click="copyText(result)" :disabled="!result">复制结果</button
      ><button @click="clearAll">清空</button>
    </div>
  </section>
</template>
