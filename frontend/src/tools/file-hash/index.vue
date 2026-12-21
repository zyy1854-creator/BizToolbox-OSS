<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['file', '本地文件', null],
  ['expected', '预期 SHA-256（可选）', ''],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
