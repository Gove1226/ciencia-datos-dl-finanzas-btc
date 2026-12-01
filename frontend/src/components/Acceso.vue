<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, borrarClave, ErrorApi, guardarClave } from "../api";

const emit = defineEmits<{ (e: "entrar"): void }>();
const clave = ref("");
const error = ref("");
const version = ref("");

onMounted(async () => {
  try {
    version.value = (await api<{ version: string }>("/salud")).version;
  } catch {
    error.value = "No hay conexión con el backend. ¿Está corriendo en el puerto 8000?";
  }
});

async function entrar() {
  error.value = "";
  guardarClave(clave.value);
  try {
    await api("/estado");
    emit("entrar");
  } catch (e) {
    borrarClave();
    error.value = e instanceof ErrorApi && e.estado === 401 ? "Clave incorrecta." : `No se pudo conectar: ${(e as Error).message}`;
  }
}
</script>

<template>
  <main class="acceso">
    <h1>Bot de trading MEXC <small v-if="version">v{{ version }}</small></h1>
    <p class="mudo">Escribe la clave de acceso (<code>APP_API_KEY</code> de tu archivo <code>.env</code>). Solo se guarda en esta pestaña.</p>
    <input v-model="clave" type="password" placeholder="Clave de acceso" autofocus @keyup.enter="entrar" />
    <button @click="entrar">Entrar</button>
    <p v-if="error" class="error">{{ error }}</p>
  </main>
</template>
