// Every scheme, light and dark, passes the contrast rules in contrast.ts.
import { describe, expect, it } from "@jest/globals";

import { failures, ratio } from "./contrast";
import { SCHEMES } from "./schemes";

describe("contrast", () => {
  it("matches the WCAG formula on known pairs", () => {
    expect(ratio("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(ratio("#777777", "#ffffff")).toBeCloseTo(4.48, 2);
  });

  for (const scheme of Object.values(SCHEMES)) {
    for (const mode of ["light", "dark"] as const) {
      it(`${scheme.label}, ${mode}`, () => {
        expect(failures(scheme[mode])).toEqual([]);
      });
    }
  }
});
