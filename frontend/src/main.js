import { createApp } from 'vue'
import { createPinia } from 'pinia'
import 'element-plus/theme-chalk/el-switch.css'
import 'element-plus/theme-chalk/base.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import 'element-plus/theme-chalk/el-message.css'
import './style.css'
import './app/catalog.css'
import './app/jobs.css'
import App from './app/App.vue'

createApp(App).use(createPinia()).mount('#app')
