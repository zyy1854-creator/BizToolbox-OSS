<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [
  ['text', '原文'],
  ['other', '新文本'],
]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
