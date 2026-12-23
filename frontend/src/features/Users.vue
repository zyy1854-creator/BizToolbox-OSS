<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useSite } from '../shared/store'

const site = useSite()
const rows = ref([]),
  busy = ref(false),
  error = ref('')
const modal = ref(null),
  action = ref(''),
  current = ref(null)
const form = reactive({ username: '', display_name: '', password: '', admin: false })

async function reload() {
  rows.value = await site.api('/admin/users')
}
onMounted(() => reload().catch((e) => ElMessage.error(e.message)))
function open(op, row) {
  action.value = op
  current.value = row
  error.value = ''
  Object.assign(form, { username: '', display_name: '', password: '', admin: false })
  modal.value.showModal()
}
async function submit() {
  busy.value = true
  error.value = ''
  try {
    const row = current.value
    if (!row) {
      await site.api('/admin/users', 'POST', form)
    } else {
      const body =
        action.value === '重置密码'
          ? { password: form.password }
          : action.value.includes('管理员')
            ? { admin: !row.admin }
            : { active: !row.active }
      await site.api('/admin/users/' + row.id, 'PATCH', body)
    }
    modal.value.close()
    ElMessage.success('账号已更新')
    if (row?.id === site.user.id) site.clear()
    else await reload()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="card">
    <div class="row heading">
      <h2>
        平台账号 <small>{{ rows.length }}</small>
      </h2>
      <button class="primary" @click="open('创建账号')"><Plus />创建账号</button>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>用户</th>
            <th>角色</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in rows" :key="u.id">
            <td>
              <strong>{{ u.display_name }}</strong><small>{{ u.username }}</small>
            </td>
            <td>{{ u.admin ? '管理员' : '普通用户' }}</td>
            <td>
              <span class="badge" :class="{ warn: !u.active || u.must_change }">{{
                !u.active ? '已停用' : u.must_change ? '待改密' : '正常'
              }}</span>
            </td>
            <td>
              <div class="actions">
                <button v-if="u.id !== site.user.id" @click="open('重置密码', u)">重置密码</button>
                <button @click="open(u.admin ? '取消管理员' : '设为管理员', u)">
                  {{ u.admin ? '取消管理员' : '设为管理员' }}
                </button>
                <button :class="{ danger: u.active }" @click="open(u.active ? '停用账号' : '启用账号', u)">
                  {{ u.active ? '停用' : '启用' }}
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
  <dialog ref="modal" aria-labelledby="account-dialog-title" @close="form.password = ''">
    <form @submit.prevent="submit">
      <h2 id="account-dialog-title">{{ action }}</h2>
      <p v-if="current" class="muted">将对 {{ current.username }} 执行此操作，已有会话会立即失效。</p>
      <template v-else>
        <label
          >登录名<input
            v-model.trim="form.username"
            required
            maxlength="40"
            autocomplete="off"
            placeholder="3–40 位英文、数字、点、下划线或短横线"
        /></label>
        <label>显示名<input v-model.trim="form.display_name" maxlength="64" required /></label>
        <label class="checkbox"><input type="checkbox" v-model="form.admin" />授予管理员权限</label>
      </template>
      <label v-if="!current || action === '重置密码'"
        >临时密码<input
          v-model="form.password"
          type="password"
          autocomplete="new-password"
          required
          minlength="10"
          maxlength="128"
          placeholder="至少 10 位，首次登录须修改"
      /></label>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="end">
        <button type="button" class="secondary" @click="modal.close()">取消</button
        ><button class="primary" :disabled="busy">确认</button>
      </div>
    </form>
  </dialog>
</template>
