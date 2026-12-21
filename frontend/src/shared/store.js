import { defineStore } from 'pinia'

export const useSite = defineStore('site', {
  state: () => ({
    tools: [],
    user: null,
    csrf: '',
    config: {},
    ready: false,
    brand: { name: 'BizToolbox', logo: '', initialized: false },
  }),
  actions: {
    async refreshTools() {
      const user = this.user
      const rows = await this.api('/tools')
      if (user === this.user) this.tools = rows
    },
    clear() {
      this.tools = []
      this.user = null
      this.csrf = ''
      this.config = {}
    },
    async api(path, method = 'GET', body) {
      const response = await fetch('/api' + path, {
        method,
        credentials: 'same-origin',
        cache: 'no-store',
        headers:
          method === 'GET'
            ? {}
            : {
                'Content-Type': 'application/json',
                'X-CSRF-Token': this.csrf,
              },
        body: body === undefined ? undefined : JSON.stringify(body),
      })
      const data = await response.json().catch(() => ({}))
      if (response.status === 401) this.clear()
      if (!response.ok) {
        throw Object.assign(new Error(data.detail || '请求失败，请稍后重试'), { status: response.status })
      }
      return data
    },
    async load() {
      this.brand = await this.api('/bootstrap')
      if (this.brand.initialized) {
        try {
          await this.accept(await this.api('/auth/me'))
        } catch (error) {
          if (error.status !== 401) throw error
        }
      }
      this.ready = true
    },
    async accept(session) {
      this.config = session.user.must_change ? {} : await this.api('/settings')
      this.csrf = session.csrf
      this.user = session.user
    },
  },
})
