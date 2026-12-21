<script setup>
import { ref, computed, nextTick, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useSite } from '../shared/store'
import { releaseFields, upload } from '../shared/library.mjs'
const props = defineProps({ module: String, categories: Array })
const emit = defineEmits(['saved'])
const site = useSite(),
  software = props.module === 'software'
const dialog = ref(),
  draft = ref({}),
  mode = ref(''),
  source = ref('file'),
  error = ref(''),
  busy = ref(false)
const file = ref(null),
  expected = ref(''),
  staged = ref(null),
  progress = ref(null)
let transfer
const review = computed(() => ['published', 'rejected', 'removed'].includes(mode.value))
const titles = {
  published: '通过审核',
  rejected: '驳回分享',
  removed: '下架分享',
  disable: '停用版本',
  enable: '启用版本',
  create: software ? '发布软件' : '提交分享',
  edit: software ? '编辑版本' : '更新分享',
}
async function open(operation, row = {}) {
  mode.value = operation
  draft.value = {
    name: '',
    description: '',
    version: '',
    category_id: props.categories[0]?.id || '',
    license_note: '',
    enabled: true,
    website: '',
    ...row,
    reason: '',
  }
  source.value = row.website ? 'web' : 'file'
  file.value = staged.value = null
  expected.value = error.value = ''
  await nextTick()
  dialog.value.showModal()
}
defineExpose({ open })
function reset() {
  mode.value = ''
  file.value = staged.value = null
  draft.value = {}
}
function selectFile(e) {
  file.value = e.target.files[0]
  staged.value = null
}
function cancel() {
  transfer?.abort()
}
onUnmounted(cancel)
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  const row = draft.value,
    op = mode.value
  const path = '/' + props.module + (row.id ? '/' + row.id : '')
  try {
    if (review.value) {
      await site.api(path + '/review', 'POST', { revision: row.revision, decision: op, reason: row.reason })
    } else if (op === 'enable' || op === 'disable') {
      await site.api(path, 'PUT', { ...releaseFields(row), enabled: op === 'enable' })
    } else {
      let asset_id = software ? row.asset_id : null
      const web = software && source.value === 'web'
      if (!web && file.value) {
        if (!staged.value) {
          transfer = new AbortController()
          progress.value = 0
          staged.value = await upload(
            site,
            props.module,
            file.value,
            expected.value,
            (v) => (progress.value = v),
            transfer.signal,
          )
          transfer = null
          progress.value = null
        }
        asset_id = staged.value
      }
      if (!web && !asset_id) throw Error('请选择要上传的附件')
      const data = software
        ? { ...releaseFields(row), asset_id: web ? null : asset_id, website: web ? row.website : null }
        : { name: row.name, description: row.description, asset_id, revision: row.revision }
      await site.api(path, row.id ? 'PUT' : 'POST', data)
    }
    dialog.value.close()
    ElMessage.closeAll('success')
    ElMessage.success(software ? '软件版本已保存' : review.value ? '审核状态已更新' : '已提交审核')
    emit('saved')
  } catch (e) {
    error.value = e.message
    if (e.status === 409) staged.value = null
  } finally {
    transfer = null
    progress.value = null
    busy.value = false
  }
}
</script>
<template>
  <dialog
    ref="dialog"
    aria-labelledby="library-title"
    @cancel="busy && $event.preventDefault()"
    @close="reset"
  >
    <form v-if="mode" @submit.prevent="submit" autocomplete="off">
      <h2 id="library-title">{{ titles[mode] }}</h2>
      <fieldset :disabled="busy">
        <template v-if="review || mode === 'disable' || mode === 'enable'">
          <p class="muted">{{ draft.name }} · {{ draft.version || '修订 ' + draft.revision }}</p>
          <p v-if="mode === 'published'">通过后，所有已登录员工均可下载本次提交的附件。</p>
          <p v-else-if="mode === 'disable' || mode === 'removed'">确认后将停止对其他员工提供此版本的下载。</p>
          <label v-if="mode === 'rejected' || mode === 'removed'"
            >{{ mode === 'rejected' ? '驳回原因' : '下架说明（可选）'
            }}<textarea
              rows="3"
              v-model.trim="draft.reason"
              :required="mode === 'rejected'"
              maxlength="500"
            ></textarea>
          </label>
        </template>
        <template v-else>
          <label
            >{{ software ? '软件名称' : '分享名称' }}<input required maxlength="80" v-model.trim="draft.name"
          /></label>
          <div class="edit-grid" v-if="software">
            <label
              >分类<select required class="field" v-model="draft.category_id">
                <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option>
              </select></label
            >
            <label
              >版本号<input required maxlength="80" v-model.trim="draft.version" placeholder="例如 2.0.1"
            /></label>
          </div>
          <label
            >{{ software ? '软件说明（可选）' : '使用说明'
            }}<textarea
              :required="!software"
              maxlength="2000"
              rows="3"
              v-model.trim="draft.description"
            ></textarea>
          </label>
          <template v-if="software">
            <label
              >授权说明<input
                v-model.trim="draft.license_note"
                required
                maxlength="2000"
                placeholder="许可范围、适用部门或授权期限"
            /></label>
            <label
              >获取方式<select class="field" v-model="source">
                <option value="file">内网附件</option>
                <option value="web">官方网站</option>
              </select></label
            >
          </template>
          <label v-if="source === 'web'"
            >官网地址<input
              type="url"
              required
              v-model.trim="draft.website"
              maxlength="2083"
              placeholder="https://"
          /></label>
          <template v-else>
            <label
              >附件{{ software && draft.asset_id ? '（留空沿用原文件）' : ''
              }}<input type="file" :required="!software || !draft.asset_id" @change="selectFile"
            /></label>
            <small>单份最多 {{ site.config.max_upload_mb }} MB。仅提交有权分发的文件。</small>
            <label v-if="file"
              >预期 SHA-256（可选）<input
                pattern="[0-9a-fA-F]{64}"
                v-model.trim="expected"
                @input="staged = null"
                placeholder="填写后上传时核对 64 位摘要"
            /></label>
          </template>
          <small v-if="!software"
            >附件仅供下载，平台不会运行或自动安装。更新后需重新审核，旧版下载链接随即失效。</small
          >
        </template>
      </fieldset>
      <p role="alert" v-if="error">{{ error }}</p>
      <div class="end">
        <template v-if="progress !== null"
          ><span>{{ progress }}%</span><button type="button" @click="cancel">停止上传</button></template
        >
        <template v-else
          ><button type="button" :disabled="busy" @click="dialog.close()">取消</button
          ><button class="primary" :disabled="busy">
            {{
              busy ? '保存中…' : review ? '确认' + titles[mode] : mode === 'edit' ? '保存更新' : titles[mode]
            }}
          </button></template
        >
      </div>
    </form>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(560px, 94vw);
  max-height: 90dvh;
  overflow-wrap: anywhere;
}
fieldset {
  padding: 0;
  min-width: 0;
  border: 0;
  margin: 0;
}
select {
  color: inherit;
  font: inherit;
  margin-top: 8px;
}
textarea {
  min-height: 5em;
  padding: 10px;
}
small,
p {
  margin-top: 10px;
}
</style>
