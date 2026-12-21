<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['length', '长度', 12],
  ['upper', '大写字母', true],
  ['lower', '小写字母', true],
  ['digit', '数字', true],
  ['special', '符号', true],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
