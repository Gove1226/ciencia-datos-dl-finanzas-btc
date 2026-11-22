<script setup lang="ts">
import { ref } from "vue";
import { hayClave } from "./api";
import Acceso from "./components/Acceso.vue";

const dentro = ref(hayClave());
</script>

<template>
  <Acceso v-if="!dentro" @entrar="dentro = true" />
  <main v-else>
    <h1>Bot de trading MEXC</h1>
    <p class="mudo">Conectado. El panel se agrega en el siguiente bloque.</p>
  </main>
</template>
