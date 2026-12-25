// F95: engine/status/partial_kinds.json (what the Python "working" count
// reads for the partly built kinds) must say what the engine actually reads.
// Regenerate with `python -m mtgfish.tools.partial_kinds --write`.
import { describe, expect, it } from "vitest";
import { partialKinds, understoodWording } from "../../src/rules/dummies";

const FILES = import.meta.glob("../../status/partial_kinds.json", { eager: true, import: "default" }) as Record<string, Record<string, { accepted: string[]; rejected: string[] }>>;
const file = Object.values(FILES)[0] ?? {};

describe("partial_kinds.json is in step with UNDERSTOOD", () => {
  it("lists exactly the partly built kinds", () => {
    expect(Object.keys(file).sort()).toEqual(partialKinds());
  });
  for (const kind of partialKinds()) {
    it(`${kind}: every accepted wording is read and every rejected one isn't`, () => {
      expect(file[kind]!.accepted.filter((t) => !understoodWording(kind, t))).toEqual([]);
      expect(file[kind]!.rejected.filter((t) => understoodWording(kind, t))).toEqual([]);
      // A kind whose built wordings the grammar has come to read itself has none left to accept.
      expect(file[kind]!.accepted.length + file[kind]!.rejected.length).toBeGreaterThan(0);
    });
  }
});
