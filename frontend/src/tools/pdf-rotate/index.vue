<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
const options = {
  types: ['pdf'],
  fields: [
    ['pages', '页码范围，例如 1,3-5', ''],
    ['angle', '旋转角度', [90, 180, 270]],
  ],
  min: 1,
  max: 1,
}
</script>
<template><FileConvert :tool="tool" :options="options" /></template>
