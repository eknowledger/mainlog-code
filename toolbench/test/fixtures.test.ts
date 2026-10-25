/**
 * The tool's manifest, fixtures and samples, through the harness toolbench exports for a host's own CI.
 * The same three lines the getting-started guide shows, pointed at this folder's tools.
 */
import { describe, it } from "node:test";
import { checkToolDirectory } from "@toolbench/sdk/fixtures";

checkToolDirectory(new URL("../tools/", import.meta.url), { describe, it });
