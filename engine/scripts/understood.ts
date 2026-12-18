// F95: which wordings of the partly built placeholder kinds the engine reads.
// stdin: {"<kind>": ["<placeholder text>", ...]}; stdout: {"<kind>": {"accepted": [...], "rejected": [...]}}.
// Run by `python -m mtgfish.tools.partial_kinds --write` (bundled with esbuild).
import { readFileSync } from "fs";
import { partialKinds, understoodWording } from "../src/rules/dummies";

const input = JSON.parse(readFileSync(0, "utf8")) as Record<string, string[]>;
const out: Record<string, { accepted: string[]; rejected: string[] }> = {};
for (const kind of partialKinds()) {
  const texts = [...new Set(input[kind] ?? [])].sort();
  out[kind] = { accepted: texts.filter((t) => understoodWording(kind, t)), rejected: texts.filter((t) => !understoodWording(kind, t)) };
}
process.stdout.write(JSON.stringify(out, null, 1) + "\n");
