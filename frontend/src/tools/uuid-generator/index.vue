<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [['count', '生成数量', 1]]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
