<script setup lang="ts">
defineProps<{ titulo: string }>();
</script>

<template>
  <section class="tarjeta">
    <h2>{{ titulo }}</h2>
    <slot />
  </section>
</template>
