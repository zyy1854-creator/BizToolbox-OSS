<script setup>
import { ref } from 'vue'
const props = defineProps({ item: Object, root: Boolean })
const open = ref(props.root)
</script>
<template>
  <details v-if="item.children" :open="open" @toggle.stop="open = $event.target.open">
    <summary>
      {{ item.label ? item.label + ' · ' : '' }}{{ item.kind === '[' ? '数组' : '对象' }} ({{
        item.children.length
      }})
    </summary>
    <div v-if="open" class="branch">
      <Branch v-for="(child, i) in item.children" :key="i" :item="child" />
    </div>
  </details>
  <div v-else>{{ item.label ? item.label + ' · ' : '' }}{{ item.kind }}</div>
</template>
