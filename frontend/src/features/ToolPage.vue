<script setup>
import { provide, defineAsyncComponent } from 'vue'
import { Check, Link, ArrowLeft } from '@element-plus/icons-vue'
import { loaders } from 'virtual:tools'
import { useSite } from '../shared/store'
import { copyText } from '../shared/actions'
const props = defineProps({ tool: { type: Object, required: true } })
provide('workerEngines', props.tool.engines ?? null)
const emit = defineEmits(['back', 'submitted'])
const component = defineAsyncComponent(loaders[props.tool.id])
const url = location.origin + '/tools/' + props.tool.id
const site = useSite()
async function used() {
  if (props.tool.processing !== 'browser') return
  const body = { event_id: crypto.randomUUID() }
  for (let i = 0; i < 2; i++) {
    try {
      await site.api('/tools/' + props.tool.id + '/uses', 'POST', body)
      return
    } catch (e) {
      if (e.status === 404) {
        emit('back')
        return
      }
      if (e.status < 500) return
    }
  }
}
</script>
<template>
  <div class="row heading">
    <button class="secondary" @click="emit('back')"><ArrowLeft />全部工具</button>
    <div class="actions">
      <span class="badge"
        ><Check />{{ tool.processing === 'browser' ? '浏览器本地处理' : '内网服务器处理' }}</span
      >
      <button class="icon" title="复制直达链接" aria-label="复制直达链接" @click="copyText(url)">
        <Link />
      </button>
    </div>
  </div>
  <component :is="component" @used="used" @submitted="emit('submitted')" />
</template>
