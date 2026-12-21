<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
const options = {
  types: ['xlsx'],
  fields: [['sheets', '每个文件的工作表', ['all', 'first']]],
  min: 1,
  max: 30,
}
</script>
<template><FileConvert :tool="tool" :options="options" /></template>
