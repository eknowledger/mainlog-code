/**
 * The host's half of toolbench: where the tools are. Two literal globs, because only this page's bundler can
 * resolve these files. The manifests are eager, since a card needs its name and inputs before anything loads;
 * the modules are lazy, so each tool is a chunk of its own, fetched when that tool opens.
 */
import { RegistrySource } from "@toolbench/runtime";
import type { Manifest, ToolModule } from "@toolbench/sdk";

const manifests = import.meta.glob<Manifest>("../tools/*/tool.json", { eager: true, import: "default" });
const modules = import.meta.glob<ToolModule>("../tools/*/index.ts");

const idOf = (key: string) => key.split("/")[2]!;

export const loaders = Object.fromEntries(Object.entries(modules).map(([key, load]) => [idOf(key), load]));

export const source = new RegistrySource(
	Object.fromEntries(
		Object.entries(manifests).map(([key, manifest]) => [idOf(key), { manifest, load: loaders[idOf(key)]! }]),
	),
);
