<script setup lang="ts">
import { ref } from "vue";
import { hayClave } from "./api";
import Acceso from "./components/Acceso.vue";
import Panel from "./components/Panel.vue";

const dentro = ref(hayClave());
</script>

<template>
  <Acceso v-if="!dentro" @entrar="dentro = true" />
  <Panel v-else @salir="dentro = false" />
</template>
