import { expect, it } from "vitest";
import { EMI_TYPES, LOAN_TYPES } from "./products";

it("loan and EMI emojis are all different", () => {
  const all = [...LOAN_TYPES, ...EMI_TYPES].map((t) => t.emoji);
  expect(new Set(all).size).toBe(all.length);
});
