<script setup>
import { ref, watch, onUnmounted } from 'vue'
import { Moon, Sunny, Monitor } from '@element-plus/icons-vue'
const options = { auto: '跟随系统', light: '浅色', dark: '深色' }
const theme = ref('auto')
try {
  const saved = localStorage.getItem('biz-oss-theme')
  if (Object.hasOwn(options, saved)) theme.value = saved
} catch {}
const media = matchMedia('(prefers-color-scheme: dark)')
function apply() {
  document.documentElement.dataset.theme =
    theme.value === 'auto' ? (media.matches ? 'dark' : 'light') : theme.value
  document.documentElement.style.colorScheme = document.documentElement.dataset.theme
  document.documentElement.classList.toggle('dark', document.documentElement.dataset.theme === 'dark')
}
media.addEventListener('change', apply)
onUnmounted(() => media.removeEventListener('change', apply))
watch(
  theme,
  (value) => {
    apply()
    try {
      localStorage.setItem('biz-oss-theme', value)
    } catch {}
  },
  { immediate: true },
)
</script>
<template>
  <div class="theme">
    <component :is="theme === 'auto' ? Monitor : theme === 'dark' ? Moon : Sunny" />
    <select v-model="theme" aria-label="主题">
      <option v-for="(label, key) in options" :key="key" :value="key">{{ label }}</option>
    </select>
  </div>
</template>
