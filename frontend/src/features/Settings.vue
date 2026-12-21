<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage, ElSwitch } from 'element-plus'
import { useSite } from '../shared/store'
import Mark from '../shared/Mark.vue'

const site = useSite()
const form = reactive({ ...site.config })
const providers = ref([])
async function refreshProviders() {
  try {
    providers.value = await site.api('/auth/providers')
  } catch {
    providers.value = []
  }
}
onMounted(refreshProviders)
const busy = ref(false)
function selectLogo(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file) return
  if (file.size > 262144) return ElMessage.error('文件不能超过 256 KB')
  const reader = new FileReader()
  reader.onload = () => {
    form.logo = reader.result
  }
  reader.readAsDataURL(file)
}
async function save() {
  busy.value = true
  try {
    const result = await site.api('/admin/settings', 'PUT', form)
    site.config = result
    await refreshProviders()
    site.brand = { ...site.brand, name: result.name, logo: result.logo }
    ElMessage.success('设置已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form class="settings" @submit.prevent="save">
    <section class="card">
      <h2>组织信息</h2>
      <label>组织名称<input v-model.trim="form.name" maxlength="64" required /></label>
      <label>组织标志</label>
      <div class="upload">
        <img v-if="form.logo" class="brand-image" :src="form.logo" alt="标志预览" /><Mark v-else />
        <label class="secondary"
          >上传图片<input type="file" accept="image/png,image/jpeg" @change="selectLogo"
        /></label>
        <button type="button" v-if="form.logo" @click="form.logo = ''">恢复默认</button>
      </div>
      <small>PNG 或 JPEG，最长边 512 像素，最大 256 KB。</small>
    </section>
    <section class="card">
      <h2>文件策略</h2>
      <label
        >任务完成后保留时间（分钟）<input
          type="number"
          v-model.number="form.retention_minutes"
          min="1"
          max="10080"
          required
      /></label>
      <label
        >单个文件上传上限（MB）<input
          type="number"
          v-model.number="form.max_upload_mb"
          min="1"
          max="1024"
          required
      /></label>
      <small>新任务结束时起算保留时间。图片转 PDF 每批最多 200 MB。</small>
      <label
        >审计记录保留天数<input type="number" v-model.number="form.audit_days" min="1" max="3650" required
      /></label>
      <small>维护进程会清理超过保留期的审计和下载记录。</small>
    </section>
    <section class="card">
      <h2>功能模块</h2>
      <p class="muted">关闭后隐藏模块并停止新的上传和下载，保留已发布内容及审核状态。</p>
      <div
        class="row setting"
        v-for="(name, key) in { software: '软件中心', sharing: '工具分享' }"
        :key="key"
      >
        {{ name }}<ElSwitch v-model="form[key]" :aria-label="name" />
      </div>
    </section>
    <section class="card">
      <h2>登录方式</h2>
      <p class="muted">本地登录始终可用。企业入口需启用 HTTPS 并配置应用凭据。保存后显示入口状态。</p>
      <div
        class="row setting"
        v-for="(name, key) in {
          dingtalk: '钉钉',
          feishu: '飞书',
          wecom: '企业微信',
          auto_register: '企业成员首次登录自动建号',
        }"
        :key="key"
      >
        <span>{{ name }}</span>
        <span
          v-if="key !== 'auto_register' && site.config[key]"
          class="badge"
          :class="{ warn: !providers.includes(key) }"
          >{{
            site.brand.offline ? '离线模式不可用' : providers.includes(key) ? '入口已开放' : '配置不全'
          }}</span
        >
        <ElSwitch v-model="form[key]" :aria-label="name" />
      </div>
      <small>关闭自动建号时，成员需先用已有账号登录并绑定。开启后，新成员仅获普通权限。</small>
    </section>
    <div class="end"><button class="primary" :disabled="busy">保存设置</button></div>
  </form>
</template>
