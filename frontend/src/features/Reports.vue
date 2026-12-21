<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { manifests } from 'virtual:tools'
import { useSite } from '../shared/store'
import { totals, rate, actionName } from '../shared/report.mjs'
const tabs = { usage: '工具用量', audit: '操作审计', downloads: '下载记录' }
const names = new Map(manifests.map((m) => [m.id, m.name]))
const site = useSite(),
  tab = ref('usage'),
  day = ref(new Date().toISOString().slice(0, 10)),
  tool = ref('')
const rows = ref([]),
  busy = ref(false),
  error = ref(''),
  next = ref(null),
  retention = ref(site.config.audit_days)
const summary = computed(() => totals(rows.value))
const cards = computed(() => [
  ['成功使用', summary.value.uses],
  ['任务成功率', rate(summary.value)],
  ['取消任务', summary.value.cancelled],
  ['当前排队', summary.value.queued],
  ['正在处理', summary.value.running],
])
let ticket = 0,
  timer
async function load(more = false, silent = false) {
  const id = ++ticket
  if (!more && !silent) {
    rows.value = []
    next.value = null
  }
  if (!day.value) {
    error.value = '请选择日期'
    busy.value = false
    return
  }
  busy.value = true
  error.value = ''
  const params = new URLSearchParams({ day: day.value })
  const usage = tab.value === 'usage'
  if (usage) params.set('tool', tool.value)
  else {
    params.set('kind', tab.value)
    if (more && next.value) params.set('before', next.value)
  }
  try {
    const data = await site.api('/admin/' + (usage ? 'report' : 'records') + '?' + params)
    if (id !== ticket) return
    if (usage) rows.value = data
    else {
      rows.value = more ? [...rows.value, ...data.items] : data.items
      next.value = data.next
      retention.value = data.retention
    }
  } catch (e) {
    if (id === ticket) error.value = e.message
  } finally {
    if (id === ticket) busy.value = false
  }
}
watch([day, tab, tool], () => load())
onMounted(() => {
  load()
  timer = setInterval(() => {
    if (!document.hidden && !busy.value && tab.value === 'usage') load(false, true)
  }, 15000)
})
onUnmounted(() => {
  ticket++
  clearInterval(timer)
})
</script>
<template>
  <section class="reports">
    <div class="filters">
      <button v-for="(name, key) in tabs" :key="key" :aria-pressed="tab === key" @click="tab = key">
        {{ name }}
      </button>
    </div>
    <div class="controls">
      <label>日期（UTC）<input type="date" v-model="day" /></label>
      <label v-if="tab === 'usage'"
        >工具<select class="field" v-model="tool">
          <option value="">全部工具</option>
          <option v-for="m in manifests" :key="m.id" :value="m.id">{{ m.name }}</option>
        </select></label
      >
      <button class="secondary" :disabled="busy" @click="load()"><Refresh />刷新</button>
    </div>
    <p role="alert" v-if="error">{{ error }}</p>
    <template v-if="tab === 'usage'">
      <div class="metrics">
        <div class="card" v-for="[title, value] in cards" :key="title">
          <small>{{ title }}</small><strong>{{ value }}</strong>
        </div>
      </div>
      <section class="card">
        <h2>按工具查看</h2>
        <p class="muted">
          成功使用包括浏览器处理成功和转换成功。任务按结束日统计，成功率 = 成功 ÷（成功 +
          失败）。取消单列，无样本显示“—”。重试按新任务计。
        </p>
        <small>排队和处理中为实时数量，含正在取消的任务，每 15 秒刷新。</small>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>工具</th>
                <th>使用</th>
                <th>成功</th>
                <th>失败</th>
                <th>取消</th>
                <th>成功率</th>
                <th>排队</th>
                <th>处理中</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>{{ names.get(r.id) || r.id }}</td>
                <td>{{ r.uses }}</td>
                <td>{{ r.succeeded }}</td>
                <td>{{ r.failed }}</td>
                <td>{{ r.cancelled }}</td>
                <td>{{ rate(r) }}</td>
                <td>{{ r.queued }}</td>
                <td>{{ r.running }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
    <section v-else class="card">
      <h2>{{ tabs[tab] }}</h2>
      <p class="muted">
        保留 {{ retention }} 天。{{
          tab === 'audit'
            ? '以下为已生效的操作。'
            : '记录已授权的附件请求和官网跳转，无法确认客户端是否保存成功。'
        }}
      </p>
      <div class="record" v-for="row in rows" :key="row.id">
        <div>
          <b>{{ row.actor }} · #{{ row.actor_id }}</b
          ><small>{{ new Date(row.created_at).toISOString().slice(11, 19) }} UTC</small>
        </div>
        <div v-if="tab === 'audit'">
          <b>{{ actionName(row.action) }}</b><small
            >{{ row.action }} {{ row.target_id ? ' · 目标账号 #' + row.target_id : '' }}</small
          >
        </div>
        <div v-else>
          <b
            >{{ row.module === 'software' ? '软件中心' : '工具分享' }} ·
            {{ row.asset_id ? '下载附件' : '前往官网' }}</b
          ><small>资源 {{ row.resource_id }} · 修订 {{ row.revision }}</small
          ><small v-if="row.asset_id">附件 {{ row.asset_id }}</small>
        </div>
      </div>
      <p v-if="!rows.length && !busy && !error" class="muted">当天暂无记录</p>
      <button v-if="next" class="secondary" :disabled="busy" @click="load(true)">加载更多</button>
    </section>
  </section>
</template>
<style scoped>
.controls {
  display: flex;
  gap: 16px;
  align-items: end;
  flex-wrap: wrap;
  margin-bottom: 20px;
}
.controls label {
  min-width: 0;
  margin: 0;
}
.controls button {
  min-height: 46px;
}
select {
  color: inherit;
  font: inherit;
  margin-top: 8px;
}
.metrics {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(124px, 1fr));
  margin-bottom: 20px;
}
.metrics .card {
  padding: 16px;
}
strong {
  display: block;
  font-size: 24px;
  margin-top: 5px;
  font-variant-numeric: tabular-nums;
}
.record {
  display: grid;
  grid-template-columns: minmax(125px, 24%) minmax(0, 1fr);
  gap: 14px;
  border-top: 1px solid var(--line);
  padding: 14px 0;
  overflow-wrap: anywhere;
}
table {
  font-variant-numeric: tabular-nums;
}
th,
td {
  padding: 14px 10px;
}
@media (max-width: 580px) {
  .record {
    grid-template-columns: 1fr;
    gap: 4px;
  }
  .controls label {
    width: 100%;
  }
}
</style>
