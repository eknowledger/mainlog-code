import { defineConfig } from "vite";

export default defineConfig({
	// The tools live beside this folder, not inside it, so the dev server has to be allowed to read them.
	server: { fs: { allow: [".."] } },
});
