<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
const options = { types: ['xls', 'xlsx'], fields: [], min: 1, max: 1 }
</script>
<template><FileConvert :tool="tool" :options="options" /></template>
