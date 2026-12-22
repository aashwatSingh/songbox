/** Numbers the home page shows. page.test.ts checks them against docs/BENCHMARKS.md. */
export const WORD_TIMING = {
  medianErrorMs: 68.2,
  goalMs: 50,
  withinGoalPercent: 37.2,
  words: 2188,
  songs: 7,
};

/** One real run on an RTX 4060 laptop. estimates.ts is fitted to the same run. */
export const TIMED_RUN = {
  songSeconds: 231.8,
  separateSeconds: 21.1,
  transcribeSeconds: 69.6,
  packageSeconds: 77.0,
};
