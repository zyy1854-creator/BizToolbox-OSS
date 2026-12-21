<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['text', '时间戳或日期', ''],
  ['mode', '转换方向', ['时间戳转日期', '日期转时间戳']],
  ['unit', '时间戳单位', ['秒', '毫秒']],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
