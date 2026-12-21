<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
const options = { types: ['pdf'], fields: [], min: 2, max: 30 }
</script>
<template><FileConvert :tool="tool" :options="options" /></template>
