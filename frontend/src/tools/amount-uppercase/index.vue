<script setup>
import LocalTool from '../../shared/LocalTool.vue'
import tool from './manifest.json'
import { run } from './logic.mjs'
const options = [['text', '金额（元）', '']]
</script>
<template><LocalTool :tool="tool" :options="options" :run="run" /></template>
