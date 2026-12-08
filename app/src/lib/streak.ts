// The reading streak from the rows the daily job stores in reading_days (pipeline/src/memex/rank/streak.py decides
// which days count; the app only counts them). Days without cards have no row, so they neither count nor break it.
export type ReadingDay = { feed_date: string; shown: number; looked: number; attention: number; counted: boolean };

export function currentAndBest(days: ReadingDay[]): { current: number; best: number } {
  let current = 0;
  let best = 0;
  for (const d of [...days].sort((a, b) => a.feed_date.localeCompare(b.feed_date))) {
    current = d.counted ? current + 1 : 0;
    best = Math.max(best, current);
  }
  return { current, best };
}

export function streakLine(days: ReadingDay[]): string {
  const { current, best } = currentAndBest(days);
  if (current === 0 && best === 0) return "No streak yet";
  const now = `${current}-day streak`;
  return best > current ? `${now} · best ${best}` : now;
}
