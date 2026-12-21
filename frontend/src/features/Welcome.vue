<script setup>
import { computed, reactive, ref, onMounted } from 'vue'
import { useSite } from '../shared/store'
import { authorize, platforms, workbenchEntry, takeNotice } from '../shared/enterprise'
import Mark from '../shared/Mark.vue'
import { ArrowRight, Lock, User, Key, OfficeBuilding, View, Hide } from '@element-plus/icons-vue'

const site = useSite()
const first = computed(() => !site.brand.initialized)
const form = reactive({ name: '', key: '', username: '', password: '' })
const busy = ref(false),
  error = ref(''),
  visible = ref(false)
const providers = ref([]),
  fallback = ref(false)
async function enterprise(key, web = false) {
  if (busy.value) return
  busy.value = true
  form.password = ''
  error.value = ''
  try {
    await authorize(site, key, 'login', web)
  } catch (e) {
    busy.value = false
    error.value = e.message
    fallback.value = key === 'dingtalk'
  }
}
onMounted(async () => {
  if (first.value) return
  error.value = takeNotice()
  const entry = workbenchEntry()
  try {
    providers.value = (await site.api('/auth/providers')).filter((k) => Object.hasOwn(platforms, k))
    if (entry) {
      history.replaceState({}, '', '/')
      if (providers.value.includes(entry) && !error.value) await enterprise(entry)
      else if (!error.value) error.value = '该工作台入口不可用，请使用本地账号或其他方式登录'
    }
  } catch {
    error.value = '暂时无法读取企业登录方式，仍可使用本地账号'
  }
})
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const credentials = { username: form.username, password: form.password }
    if (first.value) {
      await site.api('/setup', 'POST', form)
      form.key = ''
      site.brand = await site.api('/bootstrap')
    }
    await site.accept(await site.api('/auth/login', 'POST', credentials))
  } catch (e) {
    if (e.status === 409) await site.load()
    error.value = e.status ? e.message : '无法连接服务，请检查网络'
  } finally {
    busy.value = false
    form.password = ''
  }
}
</script>

<template>
  <main class="welcome">
    <section class="cover">
      <div class="wordmark"><Mark />BizToolbox</div>
      <div class="intro">
        <h1>企业工具箱</h1>
        <p>在自己的网络里，处理日常办公数据。</p>
      </div>
      <svg class="art" viewBox="0 0 500 380" aria-hidden="true">
        <defs>
          <pattern id="dots" width="28" height="28" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1.5" fill="#97d0b9" opacity=".5" />
          </pattern>
          <linearGradient id="face" x2=".5" y2="1">
            <stop stop-color="#89e2be" />
            <stop offset="1" stop-color="#50b99f" />
          </linearGradient>
        </defs>
        <rect width="500" height="380" fill="url(#dots)" />
        <path d="M55 295 248 222 456 287 253 368Z" fill="#0a443f" opacity=".7" />
        <path d="M83 169 223 120 411 171 269 233Z" fill="#80cbb3" />
        <path d="M83 169 223 120 223 227 83 270Z" fill="#248c7c" />
        <path d="M223 120 411 171 411 272 223 227Z" fill="#155f55" />
        <g transform="translate(116 59) rotate(-13 70 85)">
          <rect width="135" height="167" rx="12" fill="#ffd486" />
          <rect x="14" y="21" width="66" height="11" rx="5" fill="#b7782c" />
          <path d="M15 60H118M15 87H118M15 114H118M51 55V140M88 55V140" stroke="#ce903b" stroke-width="3" />
        </g>
        <g transform="translate(210 40) rotate(10 80 91)">
          <path d="M12 0H109L157 45V180H0V12Q0 0 12 0" fill="#f1fcf7" />
          <path d="M109 0V35Q109 45 119 45H157Z" fill="#b1daca" />
          <path
            d="M26 39H72M26 70H125M26 91H125M26 112H95"
            stroke="#5baa96"
            stroke-width="7"
            stroke-linecap="round"
          />
        </g>
        <path d="M83 169 269 225 269 334 83 276Z" fill="url(#face)" />
        <path d="M269 225 411 171 411 280 269 334Z" fill="#31967f" />
        <path d="M83 211 269 268 411 214" fill="none" stroke="#136359" stroke-width="4" />
        <path d="M154 216 194 228V261L154 249Z" fill="#ffcd76" stroke="#19695d" stroke-width="3" />
        <path
          d="M387 59v42M366 80h42M65 86v25M52 99h26"
          stroke="#ffe1a6"
          stroke-width="5"
          stroke-linecap="round"
        />
      </svg>
      <small>BizToolbox OSS</small>
    </section>
    <section class="entry">
      <form @submit.prevent="submit" class="entry-form">
        <div class="wordmark mobile-brand"><Mark />BizToolbox</div>
        <img v-if="site.brand.logo" class="brand-image" :src="site.brand.logo" alt="" />
        <h2>{{ first ? '初始化工作台' : site.brand.name }}</h2>
        <p class="muted">{{ first ? '创建首个本地管理员，完成后将自动登录。' : '使用本地账号登录工作台' }}</p>
        <p v-if="site.brand.offline" class="muted">
          离线模式下仅支持本地登录，企业登录、外部链接与云端识别不可用。
        </p>
        <template v-if="first">
          <label
            >组织名称
            <div class="field">
              <OfficeBuilding /><input
                v-model.trim="form.name"
                placeholder="例如 星河科技"
                maxlength="64"
                required
              /></div
          ></label>
          <label
            >初始化密钥
            <div class="field">
              <Key /><input
                v-model.trim="form.key"
                type="password"
                autocomplete="off"
                placeholder="部署时生成的 BIZ_SETUP_KEY"
                required
              /></div
          ></label>
        </template>
        <label
          >{{ first ? '管理员登录名' : '登录名' }}
          <div class="field">
            <User /><input
              v-model.trim="form.username"
              required
              autocomplete="username"
              placeholder="输入登录名"
              maxlength="40"
            /></div
        ></label>
        <label
          >密码
          <div class="field">
            <Lock /><input
              v-model="form.password"
              :type="visible ? 'text' : 'password'"
              minlength="10"
              maxlength="128"
              required
              :autocomplete="first ? 'new-password' : 'current-password'"
              :placeholder="first ? '至少 10 位' : '输入密码'"
            />
            <button
              class="icon"
              type="button"
              :aria-label="visible ? '隐藏密码' : '显示密码'"
              @click="visible = !visible"
            >
              <Hide v-if="visible" /><View v-else />
            </button></div
        ></label>
        <p v-if="error" role="alert">{{ error }}</p>
        <button class="primary wide" :disabled="busy">
          {{ busy ? '请稍候…' : first ? '创建并进入工作台' : '登录' }}<ArrowRight />
        </button>
        <template v-if="!first && providers.length">
          <div class="enterprise-title">企业登录</div>
          <div class="enterprise-buttons">
            <button
              type="button"
              class="secondary"
              :disabled="busy"
              v-for="key in providers"
              :key="key"
              @click="enterprise(key)"
            >
              {{ platforms[key] }}
            </button>
          </div>
          <button
            v-if="fallback"
            type="button"
            class="secondary wide"
            :disabled="busy"
            @click="enterprise('dingtalk', true)"
          >
            改用钉钉网页授权
          </button>
        </template>
      </form>
    </section>
  </main>
</template>

<style scoped>
.enterprise-title {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 22px 0 14px;
  font-size: 13px;
  color: var(--muted);
}
.enterprise-title::before,
.enterprise-title::after {
  content: '';
  height: 1px;
  flex: 1;
  background: var(--line);
}
.enterprise-buttons {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.enterprise-buttons button {
  flex: 1;
  white-space: nowrap;
  padding-inline: 10px;
}
</style>
