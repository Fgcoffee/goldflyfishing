import { defineConfig } from "vitest/config";

/** The ablation sweep (test/sweep/ablation.ts): run by hand, over exported card documents. */
export default defineConfig({ test: { include: ["test/sweep/*.sweep.ts"], testTimeout: 0, hookTimeout: 0 } });
