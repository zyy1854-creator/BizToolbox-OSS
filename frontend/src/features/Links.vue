<script setup>
import { ref, onMounted, computed } from 'vue'
import { useSite } from '../shared/store'
import { ElMessage } from 'element-plus'
const props = defineProps({ admin: Boolean, query: String })
const site = useSite(),
  rows = ref([]),
  deleting = ref(null),
  busy = ref(false),
  error = ref('')
const blank = () => ({ name: '', url: '', enabled: true, position: 100 })
const form = ref(blank())
const endpoint = props.admin ? '/admin/links' : '/links'
const visible = computed(() =>
  rows.value.filter(
    (row) =>
      !props.query || (row.name + ' ' + row.host).toLowerCase().includes(props.query.toLowerCase().trim()),
  ),
)
async function load() {
  try {
    rows.value = (await site.api(endpoint))
      .map((row) => ({ ...row, host: new URL(row.url).host }))
      .filter((row) => props.admin || new URL(row.url).hostname !== location.hostname)
  } catch {
    error.value = '外链读取失败，请刷新重试'
  }
}
async function save(remove = false) {
  if (busy.value) return
  const { name, url, enabled, position, id } = form.value
  if (remove && (!id || deleting.value !== id)) return
  deleting.value = null
  busy.value = true
  error.value = ''
  try {
    await site.api(
      endpoint + (id ? '/' + id : ''),
      remove ? 'DELETE' : id ? 'PUT' : 'POST',
      remove ? {} : { name, url, enabled, position },
    )
    ElMessage.success(remove ? '外链已删除' : '外链已保存')
    form.value = blank()
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
onMounted(load)
</script>
<template>
  <section class="card links" v-if="admin || visible.length || error || site.brand.offline">
    <h2>{{ admin ? '外链管理' : '外部链接' }}</h2>
    <small v-if="site.brand.offline">离线模式下外部链接不可用。</small>
    <small v-else>外链在新窗口打开，离线时可能无法访问。</small>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="row" v-for="row in visible" :key="row.id">
      <span v-if="site.brand.offline">{{ row.name }} · {{ row.host }}</span>
      <a v-else :href="row.url" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer"
        >{{ row.name }} ↗ <small>{{ row.host }}</small></a
      >
      <button v-if="admin" :disabled="busy" @click="deleting = null; form = { ...row }">
        {{ row.enabled ? '编辑' : '已停用 · 编辑' }}
      </button>
    </div>
    <form v-if="admin" autocomplete="off" @submit.prevent="save()">
      <div class="edit-grid">
        <label>外链名称<input required maxlength="64" v-model.trim="form.name" /></label>
        <label
          >HTTPS 地址（请勿填写令牌或密钥）<input
            type="url"
            maxlength="2083"
            required
            v-model.trim="form.url"
            placeholder="https://example.org/"
        /></label>
        <label
          >外链排序<input type="number" required min="0" max="9999" v-model.number="form.position"
        /></label>
        <label class="checkbox"><input type="checkbox" v-model="form.enabled" />启用外链</label>
      </div>
      <div class="actions">
        <button class="primary" :disabled="busy">{{ form.id ? '保存外链' : '新增外链' }}</button><button
          type="button"
          @click="deleting = null; form = blank()"
        >
          清空</button
        ><template v-if="form.id && deleting === form.id">
          <span>删除外链“{{ form.name }}”？</span>
          <button type="button" class="danger" :disabled="busy" @click="save(true)">确认删除</button>
          <button type="button" @click="deleting = null">保留</button>
        </template>
        <button v-else-if="form.id" type="button" class="danger" :disabled="busy" @click="deleting = form.id">删除外链</button>
      </div>
    </form>
  </section>
</template>
<style scoped>
.links,
.links .row,
.actions {
  margin-top: 16px;
}
a {
  color: inherit;
  overflow-wrap: anywhere;
}
</style>
