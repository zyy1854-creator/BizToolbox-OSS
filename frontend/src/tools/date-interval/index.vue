<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['start', '开始日期 YYYY-MM-DD', ''],
  ['end', '结束日期 YYYY-MM-DD', ''],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
