import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "vitest";

import { estimateTotalSeconds } from "@/lib/estimates";
import { LYRICS, TIMED_RUN } from "@/lib/measurements";

test("the lyric numbers on the home page are what the benchmark recorded", () => {
  const benchmarks = readFileSync(path.join(process.cwd(), "../../docs/BENCHMARKS.md"), "utf8");
  const result = benchmarks.split("\n").find((line) => line.startsWith("after: "));

  expect(result).toContain(`n=${LYRICS.words} words, errors=${LYRICS.errorPercent}%`);
  expect(result).toContain(`median timing error=${LYRICS.timingErrorMs}ms`);
});

test("the timed run on the home page agrees with the estimates fitted to it", () => {
  const measured =
    TIMED_RUN.separateSeconds + TIMED_RUN.transcribeSeconds + TIMED_RUN.packageSeconds;

  const estimate = estimateTotalSeconds(
    ["separating", "transcribing", "packaging"],
    TIMED_RUN.songSeconds,
  );

  expect(estimate).toBeCloseTo(measured, 0);
});
