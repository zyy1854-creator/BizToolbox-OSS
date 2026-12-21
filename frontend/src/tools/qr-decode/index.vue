<script setup>
import PictureTool from '../../shared/PictureTool.vue'
import tool from './manifest.json'
const options = { mode: 'qr' }
</script>
<template><PictureTool :tool="tool" :options="options" /></template>
