import { defineToolHost } from "@toolbench/runtime";
import { source } from "./registry.ts";

// The whole of a host's setup for a tool that runs on the main thread: where the tools are.
defineToolHost({ source });
