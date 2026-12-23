<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  Grid,
  User,
  Setting,
  Lock,
  SwitchButton,
  Box,
  Connection,
  Monitor,
  Operation,
  Tickets,
  DataAnalysis,
} from '@element-plus/icons-vue'
import { useSite } from '../shared/store'
import { takeNotice, workbenchEntry } from '../shared/enterprise'
import Identities from '../features/Identities.vue'
import Theme from './Theme.vue'
import Catalog from '../features/Catalog.vue'
import ManageTools from '../features/ManageTools.vue'
import ToolPage from '../features/ToolPage.vue'
import { loaders, manifests } from 'virtual:tools'
import Mark from '../shared/Mark.vue'
import Welcome from '../features/Welcome.vue'
import Jobs from '../features/Jobs.vue'
import Users from '../features/Users.vue'
import Library from '../features/Library.vue'
import Reports from '../features/Reports.vue'
import Settings from '../features/Settings.vue'

const site = useSite()
const menu = [
  { key: '', name: '工作台', icon: Grid },
  { key: 'jobs', name: '我的任务', icon: Tickets },
  { key: 'software', name: '软件中心', icon: Box, module: true },
  { key: 'sharing', name: '工具分享', icon: Connection, module: true },
  { key: 'manage-tools', name: '工具管理', icon: Operation, admin: true },
  { key: 'users', name: '账号管理', icon: User, admin: true },
  { key: 'settings', name: '平台设置', icon: Setting, admin: true },
  { key: 'reports', name: '统计与审计', icon: DataAnalysis, admin: true },
  { key: 'status', name: '服务状态', icon: Monitor, admin: true },
  { key: 'identities', name: '身份绑定', icon: Connection },
  { key: 'password', name: '修改密码', icon: Lock },
]
const choices = computed(() =>
  menu.filter(
    (m) =>
      (m.key !== 'password' || site.user?.local_password) &&
      (!m.admin || site.user?.admin) &&
      (!m.module || site.config[m.key]) &&
      (!site.user?.must_change || m.key === 'password'),
  ),
)
const view = ref(''),
  health = ref({}),
  loadError = ref(false)
const activeTool = ref(null)
let navigation = 0
const heading = computed(
  () => activeTool.value?.name || choices.value.find((m) => m.key === view.value)?.name,
)
const oldPass = ref(''),
  newPass = ref('')
let timer
async function refreshHealth() {
  try {
    health.value = await site.api('/health')
  } catch {
    health.value = { api: 'unknown', database: 'unknown' }
  }
}
async function go(key, replace = false) {
  if (!site.user) return
  const ticket = ++navigation
  let tool = null
  if (site.user.must_change) key = 'password'
  const choice = choices.value.find((m) => m.key === key)
  if (key.startsWith('tools/') && Object.hasOwn(loaders, key.slice(6))) {
    try {
      tool = await site.api('/' + key)
      if (!manifests.some((t) => t.id === tool.id && t.version === tool.version)) tool = null
    } catch {
      tool = null
    }
    if (ticket !== navigation || !site.user) return
  }
  if (!choice && !tool) {
    key = ''
    replace = true
    ElMessage.warning('该页面不可用或无权访问')
  }
  if (choice?.module) {
    try {
      await site.api('/modules/' + key)
    } catch (e) {
      key = ''
      replace = true
      ElMessage.error(e.message)
    }
  }
  if (ticket !== navigation || !site.user) return
  activeTool.value = tool
  oldPass.value = newPass.value = ''
  view.value = key
  history[replace ? 'replaceState' : 'pushState']({}, '', '/' + key)
  document.title = (heading.value || '工作台') + ' · ' + site.brand.name
  if (key === 'status') await refreshHealth()
}
const fromPath = () => go(location.pathname.slice(1), true)
watch(
  () => site.user,
  (user) => {
    if (user) ElMessage.closeAll()
    if (user) {
      const notice = takeNotice()
      if (notice) ElMessage.info(notice)
      if (workbenchEntry()) return go('', true)
      return fromPath()
    }
    navigation++
    activeTool.value = null
    view.value = oldPass.value = newPass.value = ''
    document.title = site.brand.name
  },
)
async function load() {
  loadError.value = false
  try {
    await site.load()
  } catch {
    loadError.value = true
  }
}
async function logout() {
  try {
    await site.api('/auth/logout', 'POST', {})
    site.clear()
    history.replaceState({}, '', '/')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function change() {
  try {
    await site.api('/auth/password', 'POST', { current: oldPass.value, password: newPass.value })
    site.clear()
    history.replaceState({}, '', '/')
    ElMessage.success('密码已更新，请重新登录')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    oldPass.value = newPass.value = ''
  }
}
onMounted(() => {
  load()
  window.addEventListener('popstate', fromPath)
  timer = setInterval(async () => {
    if (!site.user || document.hidden) return
    if (view.value === 'status') await refreshHealth()
    try {
      const token = site.csrf
      const current = await site.api('/auth/me')
      if (token !== site.csrf) return
      if (current.csrf !== token) {
        site.clear()
        return
      }
      if (current.modules) {
        Object.assign(site.config, current.modules)
        if (['software', 'sharing'].includes(view.value) && !current.modules[view.value]) return go('', true)
      }
      if (activeTool.value || view.value === '') {
        await site.refreshTools()
        if (activeTool.value && !site.tools.some((t) => t.id === activeTool.value.id)) await go('', true)
      }
    } catch (e) {
      if (e.status === 403) {
        site.config = await site.api('/settings')
        await go('', true)
      }
    }
  }, 15000)
})
onUnmounted(() => {
  clearInterval(timer)
  window.removeEventListener('popstate', fromPath)
})
</script>

<template>
  <Theme v-if="!site.user" class="entry-theme" />
  <div class="loading" v-if="loadError">
    服务暂不可用，请检查数据库和 API。<button class="secondary" @click="load">重试</button>
  </div>
  <div class="loading" v-else-if="!site.ready">正在连接工作台…</div>
  <Welcome v-else-if="!site.user" />
  <div class="shell" v-else>
    <aside>
      <div class="wordmark">
        <img v-if="site.brand.logo" :src="site.brand.logo" alt="" /><Mark v-else /><b>{{
          site.brand.name
        }}</b>
      </div>
      <nav>
        <button
          v-for="item in choices"
          :key="item.key"
          :class="{ selected: item.key === view }"
          :aria-current="item.key === view ? 'page' : undefined"
          @click="go(item.key)"
        >
          <component :is="item.icon" />{{ item.name }}
        </button>
      </nav>
      <div class="account">
        <div class="avatar">{{ site.user.display_name.slice(0, 1) }}</div>
        <div>
          <b>{{ site.user.display_name }}</b><small>{{ site.user.admin ? '管理员' : '普通用户' }}</small>
        </div>
        <button class="icon" aria-label="退出登录" title="退出登录" @click="logout"><SwitchButton /></button>
      </div>
    </aside>
    <main class="content">
      <header>
        <h1>{{ heading }}</h1>
        <Theme />
      </header>
      <ToolPage
        v-if="activeTool"
        :key="activeTool.id"
        :tool="activeTool"
        @back="go('')"
        @submitted="go('jobs')"
      />
      <Identities v-else-if="view === 'identities'" />
      <Jobs v-else-if="view === 'jobs'" @create="go('tools/image-to-pdf')" />
      <ManageTools v-else-if="view === 'manage-tools' && site.user.admin" />
      <Users v-else-if="view === 'users' && site.user.admin" />
      <Settings v-else-if="view === 'settings' && site.user.admin" />
      <section v-else-if="view === 'status' && site.user.admin" class="card">
        <div class="row heading">
          <h2>运行检查</h2>
          <button class="secondary" @click="refreshHealth">刷新</button>
        </div>
        <div
          v-for="(name, key) in {
            api: '应用接口',
            database: 'PostgreSQL 数据库',
            worker: '转换进程',
            maintenance: '维护进程',
          }"
          :key="key"
          class="row setting"
        >
          {{ name
          }}<span class="badge" :class="{ warn: health[key] !== 'ok' }">{{
            health[key] === 'ok' ? '正常' : health[key] === 'offline' ? '离线' : '无法确认'
          }}</span>
        </div>
        <p class="muted">每 15 秒自动刷新。转换进程离线时，浏览器工具仍可使用。</p>
      </section>
      <form v-else-if="view === 'password'" class="card narrow" @submit.prevent="change">
        <h2>{{ site.user.must_change ? '首次登录，请先修改临时密码' : '更新登录密码' }}</h2>
        <p class="muted">更新后，所有已登录设备都需重新登录。</p>
        <label
          >当前密码<input v-model="oldPass" type="password" required autocomplete="current-password"
        /></label>
        <label
          >新密码<input
            v-model="newPass"
            type="password"
            required
            minlength="10"
            maxlength="128"
            autocomplete="new-password"
            placeholder="至少 10 位"
        /></label>
        <button class="primary wide">修改并重新登录</button>
      </form>
      <Library v-else-if="view === 'software' || view === 'sharing'" :key="view" :module="view" />
      <Reports v-else-if="view === 'reports' && site.user.admin" />
      <Catalog v-else-if="!site.user.must_change && !view" @go="go" />
    </main>
  </div>
</template>
