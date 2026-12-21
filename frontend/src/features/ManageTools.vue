<script setup>
import Links from './Links.vue'
import { ref, onMounted, watch } from 'vue'
import { ElMessage, ElSwitch } from 'element-plus'
import { useSite } from '../shared/store'
const site = useSite()
const rows = ref([]),
  counts = ref({}),
  day = ref(new Date().toISOString().slice(0, 10)),
  saving = ref(false)
async function usage() {
  const date = day.value
  counts.value = {}
  if (!date) return
  try {
    const values = await site.api('/admin/usage?day=' + date)
    if (date === day.value) counts.value = values
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function load() {
  try {
    rows.value = await site.api('/admin/tools')
    await usage()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function save(row) {
  saving.value = true
  try {
    await site.api('/admin/tools/' + row.id, 'PUT', { enabled: row.enabled, position: row.position })
    await site.refreshTools()
    rows.value.sort((a, b) => a.position - b.position || a.id.localeCompare(b.id))
    await usage()
    ElMessage.success('工具设置已保存')
  } catch (e) {
    ElMessage.error(e.message)
    await load()
  } finally {
    saving.value = false
  }
}
watch(day, usage)
onMounted(load)
</script>
<template>
  <section class="card manage">
    <div class="row heading">
      <h2>工具与用量</h2>
      <div class="actions">
        <input type="date" v-model="day" aria-label="统计日期" required /><button
          class="secondary"
          @click="load"
        >
          刷新
        </button>
      </div>
    </div>
    <p class="muted">按 UTC 日期统计成功处理次数。复制、下载和打开页面不计入。排序值越小越靠前。</p>
    <form v-for="row in rows" :key="row.id" class="tool-pref" @submit.prevent="save(row)">
      <div>
        <b>{{ row.name }}</b><small>{{ row.id }}</small
        ><small v-if="row.missing.length">缺少能力 {{ row.missing.join('、') }}</small>
      </div>
      <span>{{ counts[row.id] || 0 }} 次</span>
      <label
        >排序
        <input
          type="number"
          min="0"
          max="9999"
          required
          v-model.number="row.position"
          :aria-label="row.name + '排序'"
      /></label>
      <ElSwitch
        :aria-label="row.name + '启用'"
        v-model="row.enabled"
        :disabled="!!row.missing.length || saving"
      />
      <button class="secondary" :disabled="saving">保存</button>
    </form>
  </section>
  <Links admin />
</template>
