<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
const options = {
  types: ['pdf'],
  fields: [['ocr', '启用扫描件识别（需另装离线模型）', false]],
  min: 1,
  max: 1,
}
</script>
<template><FileConvert :tool="tool" :options="options" /></template>
