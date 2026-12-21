<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['text', '输入文本'],
  ['mode', '操作', ['编码', '解码']],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
