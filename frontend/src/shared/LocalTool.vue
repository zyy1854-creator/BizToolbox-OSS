<script setup>
import { ref, onUnmounted } from 'vue'
import { copyText } from './actions'
import { checked } from './limits.mjs'
const props = defineProps({ tool: Object, options: Array, run: Function, worker: Function })
const emit = defineEmits(['used'])
function defaults() {
  return Object.fromEntries(props.options.map(([key, , v]) => [key, Array.isArray(v) ? v[0] : (v ?? '')]))
}
const values = ref(defaults()),
  output = ref(null),
  error = ref(''),
  busy = ref(false),
  picker = ref()
let active,
  timer,
  revision = 0
function reset() {
  revision++
  active?.terminate()
  active = null
  clearTimeout(timer)
  busy.value = false
  output.value = null
  error.value = ''
}
function clear() {
  reset()
  values.value = defaults()
  if (picker.value) picker.value.value = ''
}
onUnmounted(reset)
async function execute() {
  reset()
  const current = revision
  const data = { ...values.value }
  function finish(result, reason) {
    if (current !== revision) return
    reset()
    if (reason) {
      error.value = reason
      return
    }
    output.value = result
    emit('used')
  }
  try {
    checked(data)
    busy.value = true
    if (props.worker) {
      active = props.worker()
      active.onmessage = ({ data }) => finish(data.result, data.error)
      active.onerror = () => finish(null, '运行失败，请重试')
      timer = setTimeout(() => finish(null, '匹配超时，已停止。请简化表达式'), 2000)
      active.postMessage(data)
    } else finish(await props.run(data))
  } catch (e) {
    finish(null, e instanceof TypeError ? '请在安全的 HTTPS 环境中使用此工具' : e.message)
  }
}
</script>
<template>
  <form
    class="card local-form"
    autocomplete="off"
    @submit.prevent="execute"
    @input="reset"
    @keydown.ctrl.enter.prevent="execute"
  >
    <small>{{ tool.description }}</small>
    <div class="edit-grid">
      <div>
        <label
          v-for="[key, label, initial] in options"
          :key="key"
          :class="{ checkbox: typeof initial === 'boolean' }"
        >
          {{ label }}
          <textarea v-if="initial === undefined" v-model="values[key]" spellcheck="false" rows="5"></textarea>
          <select v-else-if="Array.isArray(initial)" class="field" v-model="values[key]">
            <option v-for="opt in initial" :key="opt">{{ opt }}</option>
          </select>
          <input v-else-if="typeof initial === 'boolean'" type="checkbox" v-model="values[key]" />
          <input
            v-else-if="initial === null"
            type="file"
            :ref="(el) => (picker = el)"
            @change="values[key] = $event.target.files[0]"
          />
          <input v-else-if="typeof initial === 'number'" type="number" v-model.number="values[key]" />
          <input v-else v-model="values[key]" spellcheck="false" />
        </label>
        <p role="alert" v-if="error">{{ error }}</p>
        <div class="actions">
          <button class="primary" v-if="!busy" type="submit">
            {{ tool.id.endsWith('generator') ? '生成' : '开始处理' }}
          </button>
          <button v-else type="button" class="danger" @click="reset">停止</button>
          <button type="button" @click="clear">清空</button>
        </div>
      </div>
      <div>
        <label
          >结果<textarea
            :class="{ compact: !options.some((field) => field.length === 2) }"
            readonly
            :value="output ?? ''"
            spellcheck="false"
            aria-live="polite"
            :placeholder="output === '' ? '结果为空字符串' : '处理后在这里查看结果'"
          ></textarea>
        </label>
        <button type="button" class="secondary" v-if="output" @click="copyText(output)">复制结果</button>
      </div>
    </div>
  </form>
</template>
<style scoped>
.local-form .actions {
  margin-top: 20px;
}
.local-form textarea {
  min-height: 9rem;
}
.local-form textarea.compact {
  height: 9rem;
}
.local-form [role='alert'] {
  margin-top: 16px;
}
.local-form select {
  font: inherit;
  color: inherit;
  margin-top: 8px;
}
.local-form .checkbox {
  display: inline-flex;
  margin-right: 1rem;
}
.local-form .edit-grid > div {
  min-width: 0;
}
</style>
