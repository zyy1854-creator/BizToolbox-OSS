<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['text', '输入文本'],
  ['rules', '替换规则（每行一条）'],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
