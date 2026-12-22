/** Numbers the home page shows. page.test.ts checks them against docs/BENCHMARKS.md. */
export const LYRICS = {
  words: 2188,
  songs: 7,
  errorPercent: 18.4,
  timingErrorMs: 38,
};

/** One real run on an RTX 4060 laptop. estimates.ts is fitted to the same run. */
export const TIMED_RUN = {
  songSeconds: 231.8,
  separateSeconds: 21.1,
  transcribeSeconds: 69.6,
  packageSeconds: 77.0,
};
