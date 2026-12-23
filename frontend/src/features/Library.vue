<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus, Refresh, Search, Download, Link, Box, Folder, Connection } from '@element-plus/icons-vue'
import { useSite } from '../shared/store'
import { copyText } from '../shared/actions'
import { states, visible } from '../shared/library.mjs'
import LibraryEditor from './LibraryEditor.vue'
const props = defineProps({ module: String })
const site = useSite(),
  admin = site.user.admin,
  uid = site.user.id
const software = props.module === 'software'
const items = ref([]),
  categories = ref([]),
  query = ref(''),
  category = ref(''),
  status = ref('')
const loading = ref(false),
  error = ref(''),
  editor = ref()
const panel = ref(false),
  editing = ref(''),
  name = ref(''),
  saving = ref(false)
const filtered = computed(() => visible(items.value, query.value, category.value, status.value, uid))
const filters = computed(() => [
  ['', '全部分享'],
  ['mine', '我的提交'],
  ['published', '已发布'],
  ...(admin
    ? [
        ['pending', '待审核'],
        ['rejected', '已驳回'],
        ['removed', '已下架'],
      ]
    : []),
])
function download(row) {
  return '/api/' + props.module + '/' + row.id + '/download?revision=' + row.revision
}
function domain(url) {
  return new URL(url).host
}
function size(bytes) {
  return bytes >= 1048576 ? (bytes / 1048576).toFixed(1) + ' MB' : Math.ceil(bytes / 1024) + ' KB'
}
let ticket = 0
async function load() {
  const current = ++ticket
  loading.value = true
  error.value = ''
  try {
    const rows = await site.api('/' + props.module)
    if (current !== ticket) return
    categories.value = software ? rows.categories : []
    items.value = software ? rows.items : rows
    if (!categories.value.some((c) => c.id === category.value)) category.value = ''
  } catch (e) {
    items.value = []
    categories.value = []
    error.value = e.message
  } finally {
    if (current === ticket) loading.value = false
  }
}
const deleting = ref(null)
function editCategory(c) {
  deleting.value = null
  name.value = c?.name || ''
  editing.value = c?.id || ''
}
async function saveCategory(remove) {
  if (saving.value) return
  if (remove && deleting.value !== remove.id) return
  deleting.value = null
  saving.value = true
  try {
    const id = remove?.id || editing.value
    await site.api(
      '/software/categories' + (id ? '/' + id : ''),
      remove ? 'DELETE' : id ? 'PUT' : 'POST',
      remove ? {} : { name: name.value },
    )
    editCategory()
    await load()
    ElMessage.success(remove ? '分类已删除' : '分类已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
function reset() {
  category.value = query.value = status.value = ''
}
onMounted(load)
</script>
<template>
  <section class="library">
    <div class="row heading">
      <div>
        <h2>
          {{ software ? '软件版本' : '分享广场' }} <small>{{ filtered.length }} 项</small>
        </h2>
        <small>{{
          software ? '下载前请确认授权范围和文件摘要。' : '分享包仅供下载，使用前请核对发布者与文件来源。'
        }}</small>
      </div>
      <div class="actions">
        <button class="icon" aria-label="刷新列表" @click="load"><Refresh /></button>
        <button v-if="software && admin" class="secondary" @click="panel = !panel"><Folder />分类管理</button>
        <button
          v-if="!software || admin"
          class="primary"
          @click="software && !categories.length ? (panel = true) : editor.open('create')"
        >
          <Plus />{{ software ? '发布软件' : '提交分享' }}
        </button>
      </div>
    </div>
    <section class="card categories" v-if="panel && software && admin">
      <h2>软件分类</h2>
      <small v-if="!categories.length">请先创建一个分类，再发布软件版本。</small>
      <form class="actions" @submit.prevent="saveCategory()">
        <input aria-label="分类名称" required v-model.trim="name" maxlength="80" placeholder="输入分类名称" />
        <button :disabled="saving" class="primary">{{ editing ? '保存分类' : '新增分类' }}</button>
        <button type="button" v-if="editing" @click="editCategory()">取消</button>
      </form>
      <div class="row" v-for="item in categories" :key="item.id">
        <span>{{ item.name }}</span>
        <div class="actions">
          <button @click="editCategory(item)">重命名</button
          ><template v-if="deleting === item.id">
            <span>删除此分类？</span>
            <button class="danger" :disabled="saving" @click="saveCategory(item)">确认删除</button>
            <button @click="deleting = null">保留</button>
          </template>
          <button v-else class="danger" :disabled="saving" @click="deleting = item.id">删除</button>
        </div>
      </div>
    </section>
    <div class="actions search-row">
      <div class="searchbox">
        <Search /><input
          type="search"
          v-model="query"
          :aria-label="software ? '搜索软件' : '搜索分享'"
          :placeholder="software ? '按软件名称搜索' : '按分享名称搜索'"
          maxlength="80"
          autocomplete="off"
          @keydown.esc="reset"
        />
      </div>
      <select v-if="software" v-model="category" class="field" aria-label="按分类筛选">
        <option value="">全部分类</option>
        <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
      </select>
    </div>
    <div v-if="!software" class="filters">
      <button v-for="[key, label] in filters" :key="key" :aria-pressed="status === key" @click="status = key">
        {{ label }}
      </button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="card empty" v-else-if="!filtered.length">
      <Box v-if="software" /><Connection v-else />
      <h2>
        {{
          loading
            ? '正在加载'
            : query || category || status
              ? '没有匹配的内容'
              : software
                ? '暂无软件版本'
                : '暂无分享'
        }}
      </h2>
      <button v-if="query || category || status" @click="reset">清空筛选</button>
    </div>
    <article v-for="row in filtered" :key="row.id" class="card resource">
      <div class="row">
        <h2>
          {{ row.name }} <small v-if="software">{{ row.version }}</small>
        </h2>
        <span class="badge" :class="{ warn: software ? !row.enabled : row.state !== 'published' }">{{
          software ? (row.enabled ? '可用' : '已停用') : states[row.state]
        }}</span>
      </div>
      <small
        >{{ software ? row.category : row.author + ' · 修订 ' + row.revision }} ·
        {{ new Date(row.updated_at).toLocaleString('zh-CN')
        }}<span v-if="admin"> · 资源 {{ row.id.slice(0, 8) }}</span></small
      >
      <p v-if="row.description">{{ row.description }}</p>
      <p v-if="software" class="muted">授权说明　{{ row.license_note }}</p>
      <p v-if="row.reason" class="danger">
        {{ row.state === 'removed' ? '下架说明' : '驳回原因' }}　{{ row.reason }}
      </p>
      <div class="row footprint">
        <small v-if="row.website">官网 · {{ domain(row.website) }}</small>
        <details v-else>
          <summary>{{ row.extension.toUpperCase() }} · {{ size(row.size_bytes) }} · SHA-256</summary>
          <code>{{ row.sha256 }}</code><button @click="copyText(row.sha256)">复制摘要</button>
        </details>
        <div class="actions">
          <template v-if="software && admin"
            ><button @click="editor.open('edit', row)">编辑版本</button>
            <button
              :class="{ danger: row.enabled }"
              @click="editor.open(row.enabled ? 'disable' : 'enable', row)"
            >
              {{ row.enabled ? '停用' : '启用' }}
            </button></template
          >
          <template v-if="!software">
            <button v-if="row.author_id === uid" @click="editor.open('edit', row)">更新分享</button>
            <template v-if="admin && row.state === 'pending'"
              ><button @click="editor.open('published', row)">通过审核</button
              ><button class="danger" @click="editor.open('rejected', row)">驳回</button></template
            >
            <button
              v-if="admin && row.state === 'published'"
              class="danger"
              @click="editor.open('removed', row)"
            >
              下架
            </button>
          </template>
          <small v-if="row.website && row.enabled && site.brand.offline">离线模式下官网不可用</small>
          <a
            class="secondary"
            v-else-if="row.website && row.enabled"
            :href="download(row)"
            target="_blank"
            rel="noopener noreferrer"
            referrerpolicy="no-referrer"
            ><Link />前往官网</a
          >
          <a class="secondary" v-else-if="!software || row.enabled" :href="download(row)" download
            ><Download />下载附件</a
          >
        </div>
      </div>
    </article>
    <LibraryEditor ref="editor" :module="module" :categories="categories" @saved="load" />
  </section>
</template>
<style scoped>
.library {
  overflow-wrap: anywhere;
}
.library .row,
.library .actions {
  flex-wrap: wrap;
  gap: 10px;
}
h2 small {
  display: inline-block;
  margin-left: 6px;
}
.search-row,
.categories,
.resource {
  margin: 16px 0;
}
.searchbox,
.categories input {
  flex: 1 1 200px;
  min-width: 0;
  margin: 0;
}
select {
  color: inherit;
  font: inherit;
  width: auto;
  max-width: 100%;
  margin: 0;
}
p {
  white-space: pre-wrap;
  margin: 12px 0;
}
.footprint {
  border-top: 1px solid var(--line);
  padding-top: 14px;
  margin-top: 16px;
}
summary {
  cursor: pointer;
  color: var(--muted);
}
details {
  min-width: 0;
}
code {
  display: block;
  margin: 10px 0;
  word-break: break-all;
}
.categories form {
  margin: 12px 0;
}
a {
  text-decoration: none;
}
</style>
