<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
const worker = () => new Worker(new URL('./worker.mjs', import.meta.url), { type: 'module' })
const options = [
  ['pattern', '正则表达式', ''],
  ['text', '待匹配文本'],
  ['ignore', '忽略大小写', false],
  ['multi', '多行模式', false],
]
</script>
<template><LocalTool :tool="tool" :options="options" :worker="worker" /></template>
