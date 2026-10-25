import type { Output, Tool } from "@toolbench/sdk";

type Input = { name: string };

export default {
	run({ name }): Output {
		const who = name.trim();
		if (who === "") return { kind: "error", message: "Type a name.", input: "name" };
		return { kind: "text", text: `Hello, ${who}.` };
	},
} satisfies Tool<Input>;
