<script setup>
import Links from './Links.vue'
import { computed, ref, onMounted } from 'vue'
import {
  Search,
  Link,
  ArrowRight,
  Document,
  Picture,
  OfficeBuilding,
  Grid,
  Close,
} from '@element-plus/icons-vue'
import { useSite } from '../shared/store'
import { copyText } from '../shared/actions'
import { manifests } from 'virtual:tools'
const site = useSite(),
  locationOrigin = location.origin
const emit = defineEmits(['go'])
const query = ref(''),
  category = ref(''),
  problem = ref('')
const versions = new Map(manifests.map((t) => [t.id, t.version]))
const tools = computed(() => site.tools.filter((t) => versions.get(t.id) === t.version))
const categories = computed(() => [...new Set(tools.value.map((t) => t.category))])
const found = computed(() =>
  tools.value.filter(
    (t) =>
      (!category.value || category.value === t.category) &&
      [t.name, t.category, t.id, ...(t.aliases || [])].some((s) =>
        s.toLowerCase().includes(query.value.trim().toLowerCase()),
      ),
  ),
)
async function reload() {
  problem.value = ''
  try {
    await site.refreshTools()
    if (tools.value.length !== site.tools.length) problem.value = '工具版本已变化，请刷新页面'
  } catch {
    problem.value = '工具列表加载失败，请重试'
  }
}
onMounted(reload)
</script>
<template>
  <section class="directory">
    <div class="searchbox">
      <Search /><input
        v-model="query"
        type="search"
        aria-label="搜索工具"
        placeholder="搜索工具名称、别名或分类"
        autocomplete="off"
        @keydown.esc="query = ''"
      />
      <button v-if="query" class="icon" aria-label="清除搜索" @click="query = ''"><Close /></button>
    </div>
    <div class="filters">
      <button
        v-for="item in ['', ...categories]"
        :key="item"
        :aria-pressed="category === item"
        @click="category = item"
      >
        {{ item || '全部工具' }}
      </button>
      <small aria-live="polite">{{ found.length }} 个工具</small>
    </div>
    <div v-if="problem" class="empty card">{{ problem }}<button @click="reload">重试</button></div>
    <div v-else-if="found.length" class="tool-grid">
      <article class="card tool" v-for="t in found" :key="t.id">
        <div class="row">
          <span class="tool-icon" :class="{ amber: t.icon === 'qr' }">
            <svg
              v-if="t.icon === 'code'"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="m7 6-5 6 5 6M17 6l5 6-5 6M14 3l-4 18" />
            </svg>
            <svg
              v-else-if="t.icon === 'qr'"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
            >
              <path
                d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 13v4h3v4m4-2v3m-3-8h3v2M6 6h1v1H6zM17 6h1v1h-1zM6 17h1v1H6z"
              />
            </svg>
            <Picture v-else-if="t.icon === 'image'" /><Grid v-else-if="t.icon === 'table'" /><OfficeBuilding
              v-else-if="t.icon === 'office'" /><Document v-else
          /></span>
          <button
            class="icon"
            :aria-label="'复制' + t.name + '直达链接'"
            title="复制直达链接"
            @click="copyText(locationOrigin + '/tools/' + t.id)"
          >
            <Link />
          </button>
        </div>
        <h2>
          <a :href="'/tools/' + t.id" @click.exact.prevent="emit('go', 'tools/' + t.id)">{{ t.name }}</a>
        </h2>
        <p class="muted">{{ t.description }}</p>
        <div class="row">
          <small
            >{{ t.category }} · {{ t.processing === 'browser' ? '浏览器本地处理' : '内网服务器处理' }}</small
          ><ArrowRight />
        </div>
      </article>
    </div>
    <div v-else class="empty card">
      <Grid />
      <h2>{{ query || category ? '没有匹配的工具' : '暂时没有可用工具' }}</h2>
      <button v-if="query || category" @click="query = category = ''">清空条件</button>
    </div>
    <Links v-show="!category" :query="query" />
  </section>
</template>
