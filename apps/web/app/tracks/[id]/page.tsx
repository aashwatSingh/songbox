"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useEffect, useState, type ReactNode } from "react";
import { AppNav } from "@/components/Nav";
import { getTranscription, realignTrack, type TranscriptionResponse } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";

function Page({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <>
      <AppNav />
      <main id="main">
        <div className="intro mb-8">
          <h1 className="mb-4">{title}</h1>
          <p className="byline">
            <Link href={`/tracks/${id}/play`}>Back to the player</Link>
          </p>
        </div>
        {children}
      </main>
    </>
  );
}

export default function TrackEditorPage(props: PageProps<"/tracks/[id]">) {
  const { id } = use(props.params);
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();

  useEffect(() => {
    if (!authLoading && user === null) {
      router.push("/login");
    }
  }, [authLoading, user, router]);
  const [transcription, setTranscription] = useState<TranscriptionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [wordTexts, setWordTexts] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  // Free-text entry for the case where automatic transcription found nothing at all (an
  // instrumental track, or audio Whisper genuinely couldn't get anything from) -- the word-by-word
  // editor below has no way to add words that were never detected in the first place, so that path
  // is structurally a dead end for this case. The honest fix for "we couldn't transcribe it" is
  // letting the uploader (who has the rights to the recording) supply their own lyrics -- not
  // fetching someone else's copyrighted transcription from a third party.
  const [freeTextLyrics, setFreeTextLyrics] = useState("");
  const [savingFreeText, setSavingFreeText] = useState(false);

  useEffect(() => {
    getTranscription(id)
      .then((result) => {
        setTranscription(result);
        setWordTexts(result.words.map((w) => w.text ?? ""));
      })
      .catch((err: Error) => setError(err.message));
  }, [id]);

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      const result = await realignTrack(id, wordTexts.join(" "));
      setTranscription(result);
      setWordTexts(result.words.map((w) => w.text ?? ""));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveFreeText() {
    if (!freeTextLyrics.trim()) {
      return;
    }
    setSavingFreeText(true);
    setError(null);
    try {
      const result = await realignTrack(id, freeTextLyrics.trim());
      setTranscription(result);
      setWordTexts(result.words.map((w) => w.text ?? ""));
      setFreeTextLyrics("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSavingFreeText(false);
    }
  }

  if (authLoading || user === null || (transcription === null && !error)) {
    return (
      <main id="main">
        <p className="byline">Loading…</p>
      </main>
    );
  }

  const errorMessage = error && (
    <p role="alert" className="alert mt-6">
      {error}
    </p>
  );

  if (transcription === null) {
    return (
      <Page id={id} title="Lyrics">
        {errorMessage}
      </Page>
    );
  }

  if (!transcription.lyrics_display_allowed) {
    return (
      <Page id={id} title="Lyrics">
        <p className="note">
          Lyrics can&rsquo;t be shown for this track, so there is nothing to correct.
        </p>
      </Page>
    );
  }

  if (transcription.language !== "en") {
    return (
      <Page id={id} title="Lyrics">
        <p className="note mb-6">
          You can only correct English lyrics for now. This track was detected as{" "}
          <span className="num">{transcription.language}</span>.
        </p>
        <ul className="panel">
          {transcription.words.map((word) => (
            <li key={word.idx} className="flex justify-between gap-4 py-1">
              {word.text ?? "(no text)"}
              <span className="num text-muted">
                {word.start_ms} to {word.end_ms} ms
              </span>
            </li>
          ))}
        </ul>
      </Page>
    );
  }

  if (wordTexts.length === 0) {
    return (
      <Page id={id} title="Add the lyrics">
        <p className="lede mb-7">
          No words were found in this track. It may be instrumental, or the singing was too hard to
          make out. If you have the rights to the lyrics, type or paste them here.
        </p>
        <textarea
          value={freeTextLyrics}
          onChange={(e) => setFreeTextLyrics(e.target.value)}
          rows={8}
          placeholder="Paste or type the lyrics here…"
          aria-label="Lyrics"
          className="input"
        />
        <button
          onClick={() => void handleSaveFreeText()}
          disabled={savingFreeText || !freeTextLyrics.trim()}
          className="btn btn-primary mt-5"
        >
          {savingFreeText ? "Saving..." : "Save lyrics"}
        </button>
        {errorMessage}
      </Page>
    );
  }

  return (
    <Page id={id} title="Correct the lyrics">
      <p className="lede mb-7">
        Fix any word that was heard wrong. Saving lines every word up with the audio again.
      </p>
      <div className="panel mb-6 grid grid-cols-[repeat(auto-fill,minmax(7rem,1fr))] gap-2">
        {wordTexts.map((text, idx) => (
          <input
            key={idx}
            value={text}
            onChange={(e) => {
              const next = [...wordTexts];
              next[idx] = e.target.value;
              setWordTexts(next);
            }}
            aria-label={`Word ${idx + 1}`}
            className="input px-2.5! py-1.5!"
          />
        ))}
      </div>
      <button onClick={handleSave} disabled={saving} className="btn btn-primary">
        {saving ? "Saving..." : "Save and line up"}
      </button>
      {errorMessage}
    </Page>
  );
}
