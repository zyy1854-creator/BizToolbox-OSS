<script setup>
import PictureTool from '../../shared/PictureTool.vue'
import tool from './manifest.json'
const options = { mode: 'convert' }
</script>
<template><PictureTool :tool="tool" :options="options" /></template>
