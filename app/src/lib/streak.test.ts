// The app counts the streak as rank/streak.py's current_and_best does.
import { describe, expect, it } from "@jest/globals";

import { currentAndBest, type ReadingDay, streakLine } from "./streak";

const day = (feed_date: string, counted: boolean): ReadingDay => ({ feed_date, shown: 10, looked: 10, attention: 0.7, counted });

describe("streak", () => {
  it("counts the counted days in a row up to the latest", () => {
    const days = [day("2026-12-09", true), day("2026-12-11", true), day("2026-12-10", false), day("2026-12-12", true)];
    expect(currentAndBest(days)).toEqual({ current: 2, best: 2 });
    expect(currentAndBest([day("2026-12-09", true), day("2026-12-10", true), day("2026-12-11", false)])).toEqual({
      current: 0,
      best: 2,
    });
  });

  it("says it in words", () => {
    expect(streakLine([])).toBe("No streak yet");
    expect(streakLine([day("2026-12-09", true)])).toBe("1-day streak");
    expect(streakLine([day("2026-12-08", true), day("2026-12-09", true), day("2026-12-10", false), day("2026-12-11", true)]))
      .toBe("1-day streak · best 2");
  });
});
