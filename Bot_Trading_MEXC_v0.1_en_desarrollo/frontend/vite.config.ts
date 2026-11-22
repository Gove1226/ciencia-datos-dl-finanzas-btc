import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// El navegador habla con /api y Vite lo reenvía al backend local.
// Aquí no hay claves: la clave de acceso la escribe el usuario en la pantalla de entrada.
export default defineConfig({
  plugins: [vue()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
});
