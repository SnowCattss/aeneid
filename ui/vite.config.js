import { svelte } from "@sveltejs/vite-plugin-svelte"
import { defineConfig } from "vite"

export default defineConfig({
    plugins: [svelte()],

    // npm run build: the finished pages go into the Python package, where aeneid ui serves them
    build: {
        outDir: "../aeneid/static",
        emptyOutDir: true,
    },

    // npm run dev: pages from Vite, and anything under /api passed on to aeneid ui --dev
    server: {
        proxy: { "/api": "http://127.0.0.1:8765" },
    },
})