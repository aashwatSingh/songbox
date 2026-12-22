import Link from "next/link";
import { Nav } from "@/components/Nav";
import { formatElapsed } from "@/lib/estimates";
import { TIMED_RUN, WORD_TIMING } from "@/lib/measurements";

const REPO = "https://github.com/aashwatSingh/songbox";

export default function Home() {
  const totalSeconds =
    TIMED_RUN.separateSeconds + TIMED_RUN.transcribeSeconds + TIMED_RUN.packageSeconds;

  return (
    <>
      <Nav
        home="/"
        links={[
          { href: "#how", label: "How it works", keep: true },
          { href: "#measured", label: "Results" },
          { href: "#limits", label: "Limits" },
        ]}
      >
        <Link className="btn btn-small" href="/login">
          Log in
        </Link>
      </Nav>
      <main id="main">
        <div className="hero intro">
          <p className="byline mb-4">A prototype by Aashwat Singh, September 2026</p>
          <h1 className="mb-7">SongBox</h1>
          <p className="lede mb-9">
            Upload a song you made. SongBox takes the vocals out, finds the timing of every word,
            and gives you a karaoke track that listens while you sing.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link className="btn btn-primary" href="/tracks">
              Open your library <span aria-hidden="true">→</span>
            </Link>
            <a className="btn" href={REPO}>
              Read the code <span aria-hidden="true">↗</span>
            </a>
          </div>
        </div>

        <section id="how" className="page-section">
          <h2 className="rv mb-6">How it works</h2>
          <ol className="steps">
            <li className="rv">
              <span>
                <b>Check the rights.</b> SongBox compares the audio with AcoustID, a public database
                of released music. If it matches a release, or the check can&rsquo;t be finished, the
                upload is held until an administrator reviews it.
              </span>
            </li>
            <li className="rv">
              <span>
                <b>Split the song.</b> Demucs separates the vocals, drums, bass and everything else.
              </span>
            </li>
            <li className="rv">
              <span>
                <b>Time the words.</b> Whisper writes down what is sung. For English, wav2vec2 then
                lines every word up with the audio.
              </span>
            </li>
            <li className="rv">
              <span>
                <b>Follow the melody.</b> CREPE tracks the singer&rsquo;s pitch, so there is a line
                to sing along to.
              </span>
            </li>
            <li className="rv">
              <span>
                <b>Sing.</b> Each word lights up when the original singer reaches it. With your
                microphone on, SongBox shows how often you hit the note. You can also change the key,
                the tempo and the mix.
              </span>
            </li>
          </ol>
          <p className="rv small mt-6">
            <span className="dot a" />
            Orange is always the original singer. <span className="dot b ml-3" />
            Blue is always you.
          </p>
        </section>

        <section id="measured" className="page-section">
          <h2 className="rv mb-4">What was measured</h2>
          <p className="rv note mb-7">
            Word timing was checked against JamendoLyrics, a public set of songs with every word
            timed by hand. Speed comes from one run on one laptop. Neither says how good it sounds.
          </p>
          <dl className="panel facts rv">
            <div>
              <dt>Typical error</dt>
              <dd>
                <span className="num">{WORD_TIMING.medianErrorMs} ms</span> per word. The goal was{" "}
                <span className="num">{WORD_TIMING.goalMs} ms</span>, so this misses it.
              </dd>
            </div>
            <div>
              <dt>Within the goal</dt>
              <dd>
                <span className="num">{WORD_TIMING.withinGoalPercent}%</span> of{" "}
                <span className="num">{WORD_TIMING.words.toLocaleString("en-US")}</span> words, in{" "}
                <span className="num">{WORD_TIMING.songs}</span> English songs.
              </dd>
            </div>
            <div>
              <dt>Speed</dt>
              <dd>
                <span className="num">{formatElapsed(totalSeconds)}</span> to process a song that
                lasts <span className="num">{formatElapsed(Math.round(TIMED_RUN.songSeconds))}</span>
                , on a laptop with an RTX 4060.
              </dd>
            </div>
          </dl>
        </section>

        <section id="limits" className="page-section">
          <h2 className="rv mb-5">What it doesn&rsquo;t do yet</h2>
          <ul className="limits">
            <li className="rv">Some words light up a little early or late.</li>
            <li className="rv">
              Scoring hasn&rsquo;t been tested with a real microphone and speakers in a room.
            </li>
            <li className="rv">
              This website only takes recordings you made. There is no way to add a music license.
            </li>
            <li className="rv">You can correct lyrics in English only.</li>
            <li className="rv">It isn&rsquo;t hosted anywhere. It runs on your own computer.</li>
          </ul>
        </section>

        <section id="run" className="page-section">
          <h2 className="rv mb-5">Run it</h2>
          <p className="rv">
            You need Docker, Python, Node and ffmpeg.{" "}
            <a href={`${REPO}#running-it-locally`}>The README has every step</a>.
          </p>
        </section>

        <footer className="byline page-section pt-6!">
          <p>
            Built by Aashwat Singh, Computer Science, UT Dallas, with Claude Code.{" "}
            <a href={REPO}>Source and tests</a>.
          </p>
        </footer>
      </main>
    </>
  );
}
