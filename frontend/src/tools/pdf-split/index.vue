<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
const options = { types: ['pdf'], fields: [['pages', '页码范围，例如 1,2-3', '1']], min: 1, max: 1 }
</script>
<template><FileConvert :tool="tool" :options="options" /></template>
