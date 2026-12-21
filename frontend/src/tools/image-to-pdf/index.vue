<script setup>
import FileConvert from '../../shared/FileConvert.vue'
import tool from './manifest.json'
import { validate } from './logic.mjs'
</script>
<template><FileConvert :tool="tool" :options="{ max: 30, fields: [] }" :images="validate" /></template>
