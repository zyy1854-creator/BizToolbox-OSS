<script setup>
import { ref, onMounted } from 'vue'
import { useSite } from '../shared/store'
import { authorize, platforms } from '../shared/enterprise'

const site = useSite()
const data = ref(null),
  busy = ref(false),
  error = ref(''),
  confirm = ref(''),
  fallback = ref(false)
onMounted(async () => {
  try {
    data.value = await site.api('/auth/identities')
  } catch (e) {
    error.value = e.message
  }
})
async function bind(key, web = false) {
  busy.value = true
  error.value = ''
  try {
    await authorize(site, key, 'bind', web)
  } catch (e) {
    error.value = e.message
    fallback.value = key === 'dingtalk'
    busy.value = false
  }
}
async function unlink(key) {
  busy.value = true
  error.value = ''
  try {
    await site.api('/auth/identities/' + key, 'DELETE', {})
    history.replaceState({}, '', '/')
    site.clear()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
    confirm.value = ''
  }
}
</script>

<template>
  <section class="card">
    <h2>{{ site.user.display_name }}</h2>
    <p class="muted">
      当前账号 {{ site.user.username }} ·
      {{ site.user.local_password ? '已设置本地密码' : '仅使用企业身份登录' }}
    </p>
    <p class="muted">请在登录后 10 分钟内操作，只绑定你本人使用的企业账号。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="fallback" class="secondary" :disabled="busy" @click="bind('dingtalk', true)">
      改用钉钉网页授权
    </button>
    <template v-if="data">
      <p v-if="!data.available.length" class="muted">暂无可用的企业登录方式，请联系管理员完成配置。</p>
      <div v-for="key in data.available" :key="key" class="setting">
        <div class="row">
          <strong>{{ platforms[key] }}</strong>
          <template v-if="data.linked.includes(key)">
            <span class="badge">已绑定</span>
            <button class="secondary" :disabled="busy" @click="confirm = key">解除绑定</button>
          </template>
          <button v-else class="secondary" :disabled="busy" @click="bind(key)">
            绑定{{ platforms[key] }}
          </button>
        </div>
        <template v-if="confirm === key">
          <p>解除{{ platforms[key] }}绑定后，所有设备都将退出登录。请确保还有其他登录方式。</p>
          <div class="end">
            <button class="secondary" :disabled="busy" @click="confirm = ''">取消</button>
            <button class="primary" :disabled="busy" @click="unlink(key)">确认解绑并退出</button>
          </div>
        </template>
      </div>
    </template>
  </section>
</template>
<style scoped>
p {
  margin: 14px 0;
  line-height: 1.65;
}
.row {
  flex-wrap: wrap;
}
.row strong {
  margin-right: auto;
}
</style>
