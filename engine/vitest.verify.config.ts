import { mergeConfig } from "vitest/config";
import base from "./vitest.config";

/** The same suite with every cached board checked against a fresh one: `npm run test:verify`. */
export default mergeConfig(base, { test: { setupFiles: ["./test/verify_board.ts"] } });
