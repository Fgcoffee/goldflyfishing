/**
 * Setup for `vitest --config vitest.verify.config.ts`: every cached board is
 * recomputed each time it's read, and a difference throws. It finds state a
 * static ability reads that changes without marking the board stale (CR
 * 611.3a, 604.2).
 */
import { setIncrementalBoard } from "../src/rules/cr600_spells_and_abilities/layers";

setIncrementalBoard("verify");
