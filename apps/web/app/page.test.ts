import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "vitest";

import { estimateTotalSeconds } from "@/lib/estimates";
import { TIMED_RUN, WORD_TIMING } from "@/lib/measurements";

test("the word timing on the home page is what the benchmark recorded", () => {
  const benchmarks = readFileSync(path.join(process.cwd(), "../../docs/BENCHMARKS.md"), "utf8");
  const { words, medianErrorMs, goalMs, withinGoalPercent } = WORD_TIMING;

  expect(benchmarks).toContain(
    `en: n=${words} words, median error=${medianErrorMs}ms, within ${goalMs}ms=${withinGoalPercent}%`,
  );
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
