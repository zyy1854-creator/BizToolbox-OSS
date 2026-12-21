<script setup>
import { ref } from 'vue'
import { transform } from './logic.mjs'
const emit = defineEmits(['used'])
const input = ref(''),
  result = ref('')
function run() {
  result.value = transform(input.value)
  if (result.value) emit('used')
}
</script>
<template>
  <section class="card">
    <textarea
      v-model="input"
      aria-label="文本输入"
      @input="result = ''"
      spellcheck="false"
      autocomplete="off"
    ></textarea>
    <div class="actions">
      <button class="primary" :disabled="!input.trim()" @click="run">处理文本</button
      ><button @click="input = result = ''">清空</button>
    </div>
    <output>{{ result }}</output>
  </section>
</template>
