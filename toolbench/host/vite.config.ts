import { toolbench } from "@toolbench/runtime/vite";
import { defineConfig } from "vite";

export default defineConfig({
	// Checks every tool.json at build time, so the page never downloads the manifest checker, and a bad manifest
	// fails the build (or shows Vite's error overlay in `npm run dev`) naming the file and the field.
	plugins: [toolbench()],
	// The tools live beside this folder, not inside it, so the dev server has to be allowed to read them.
	server: { fs: { allow: [".."] } },
});
