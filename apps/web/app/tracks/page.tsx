"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  deleteTrack,
  listTracks,
  logout,
  toggleBookmark,
  uploadTrack,
  type TrackSummary,
} from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import {
  pendingStages,
  runMissingPipelineStages,
  TRANSCRIPTION_LANGUAGES,
  type PipelineStage,
} from "@/lib/pipeline";
import { AppNav } from "@/components/Nav";
import { PipelineProgress } from "@/components/PipelineProgress";

function BookmarkIcon({ filled }: { filled: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill={filled ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth={1.5}
      className="h-4 w-4"
    >
      <path d="M6 3h12v18l-6-4-6 4V3z" strokeLinejoin="round" />
    </svg>
  );
}

function TrashIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.5} className="h-4 w-4">
      <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function formatDuration(seconds: number | null): string | null {
  if (seconds === null) {
    return null;
  }
  const total = Math.round(seconds);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

/** Held and rejected tracks can't be processed, so they don't count as waiting for lyrics. */
function needsLyrics(track: TrackSummary): boolean {
  return track.status === "passed" && !track.has_transcription;
}

function TrackChip({ track }: { track: TrackSummary }) {
  if (track.status === "pending_review") return <span className="chip strong">on hold</span>;
  if (track.status === "rejected") return <span className="chip strong">rejected</span>;
  if (track.status === "taken_down") return <span className="chip strong">taken down</span>;
  if (!track.has_transcription) return <span className="chip soft">no lyrics</span>;
  return <span className="chip quiet">ready</span>;
}

// Stored with every upload as the uploader's rights statement, so the form has to show it.
const UPLOAD_ATTESTATION = "I made this recording";

export default function TracksPage() {
  const router = useRouter();
  const { user, loading: authLoading, refresh } = useAuth();
  const [tracks, setTracks] = useState<TrackSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showUpload, setShowUpload] = useState(false);
  // Multiple files, not one. The server processes a single heavy job at a time (one global
  // inference lock), so a batch is uploaded and processed SEQUENTIALLY -- firing them in parallel
  // would just queue on that lock while making failures harder to attribute to a file.
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadArtist, setUploadArtist] = useState("");
  // "" = let Whisper auto-detect (the default and the historical behavior). Setting it pins
  // decoding to that language, which is what makes a non-English song transcribe correctly:
  // auto-detection is the step that fails, not decoding.
  const [uploadLanguage, setUploadLanguage] = useState("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [busyTrackId, setBusyTrackId] = useState<string | null>(null);
  // Tracks the auto-processing chain (separate -> transcribe -> package) that kicks off right
  // after a passed upload. processingTrackId is null when nothing is running.
  const [processingTrackId, setProcessingTrackId] = useState<string | null>(null);
  const [processingStage, setProcessingStage] = useState<PipelineStage | null>(null);
  const [processingError, setProcessingError] = useState<string | null>(null);
  // Stages this run will actually execute, the track's duration, and the start time -- the
  // three inputs PipelineProgress needs to size the bar to the real remaining work.
  const [processingStages, setProcessingStages] = useState<PipelineStage[]>([]);
  const [processingDuration, setProcessingDuration] = useState<number | null>(null);
  const [processingStartedAt, setProcessingStartedAt] = useState<number>(0);
  // Batch bookkeeping, shown as "song 2 of 5" alongside the per-track progress bar.
  const [batchTotal, setBatchTotal] = useState(0);
  const [batchDone, setBatchDone] = useState(0);
  const [batchLabel, setBatchLabel] = useState<string | null>(null);
  const [batchFailures, setBatchFailures] = useState<string[]>([]);
  // Tracks the user has ticked for a bulk "Generate lyrics" run.
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [dragActive, setDragActive] = useState(false);
  // The file input stays mounted at all times, even while the form is hidden. Browsers only honor
  // input.click() from inside a real user gesture, so "Upload track" has to reach an already-
  // mounted node synchronously in its own onClick -- mounting the input as a side effect of
  // opening the form and clicking it afterwards loses the gesture and the picker silently
  // never opens.
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Prefill the title from the filename so uploads stop defaulting to "Untitled", but never
  // overwrite something already typed. With several files the per-file title is derived from each
  // filename instead, so the shared Title box only applies to a single-file upload.
  const selectFiles = (files: File[]) => {
    setUploadFiles(files);
    if (files.length > 0) {
      setUploadError(null);
      if (files.length === 1) {
        setUploadTitle((current) => current || files[0].name.replace(/\.[^.]+$/, ""));
      }
    }
  };

  const titleForFile = (file: File, index: number, total: number): string =>
    total === 1 && uploadTitle ? uploadTitle : file.name.replace(/\.[^.]+$/, "");

  const openFilePicker = () => {
    setShowUpload(true);
    fileInputRef.current?.click();
  };

  const reloadTracks = () => {
    listTracks()
      .then(setTracks)
      .catch((err: Error) => setError(`Could not load tracks: ${err.message}`));
  };

  useEffect(() => {
    if (!authLoading && user === null) {
      router.push("/login");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    if (user === null) {
      return;
    }
    reloadTracks();
  }, [user]);

  // Fetches the track's CURRENT has_stems/has_transcription (never trusts a stale snapshot) and
  // runs whichever pipeline stages it's still missing. Safe to call again after a failure -- it
  // re-checks real state each time, so it never re-runs a stage that already succeeded (see
  // runMissingPipelineStages' own docstring for why that matters specifically for /separate).
  const runPipelineFor = async (trackId: string) => {
    setProcessingTrackId(trackId);
    setProcessingError(null);
    try {
      const current = await listTracks();
      const track = current.find((t) => t.track_id === trackId);
      if (!track) {
        throw new Error("track not found");
      }
      setProcessingStages(pendingStages(track));
      setProcessingDuration(track.duration_seconds);
      setProcessingStartedAt(Date.now());
      await runMissingPipelineStages(track, setProcessingStage);
      setProcessingTrackId(null);
      setProcessingStage(null);
      reloadTracks();
    } catch (err) {
      setProcessingError(err instanceof Error ? err.message : "Processing failed.");
    }
  };

  /**
   * Uploads every selected file, then runs the pipeline for each that passed the rights gate.
   *
   * Strictly sequential, and deliberately so: the backend serializes heavy jobs behind one global
   * inference lock, so parallel requests would queue there anyway while making it much harder to
   * say which file failed. One slow file also must not abort the rest -- each is caught
   * individually and reported at the end, so a single bad file in a batch of ten does not cost
   * the other nine.
   */
  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (uploadFiles.length === 0) {
      return;
    }
    const files = uploadFiles;
    // Captured before the form resets below, alongside `files`, so the value that reaches the
    // pipeline is the one that was selected for THIS upload. Deliberately not cleared afterwards:
    // someone uploading a Hindi album uploads several, and re-picking the language every time
    // would be the annoying half of "remembered settings".
    const language = uploadLanguage;
    setUploadError(null);
    setUploading(true);
    setBatchFailures([]);
    setBatchTotal(files.length);
    setBatchDone(0);

    const uploaded: { id: string; label: string }[] = [];
    const failures: string[] = [];

    try {
      for (const [i, file] of files.entries()) {
        setBatchLabel(`Uploading ${file.name}`);
        try {
          const result = await uploadTrack(
            file,
            UPLOAD_ATTESTATION,
            titleForFile(file, i, files.length),
            uploadArtist,
            language
          );
          // Only a "passed" upload has real content to process -- one held for manual review
          // has nothing for separate/transcribe/package to work with yet.
          if (result.status === "passed") {
            uploaded.push({ id: result.track_id, label: file.name });
          } else {
            failures.push(`${file.name} is on hold until an administrator reviews it.`);
          }
        } catch (err) {
          failures.push(`${file.name}: ${err instanceof Error ? err.message : "upload failed"}`);
        }
        setBatchDone(i + 1);
      }

      setUploadFiles([]);
      setUploadTitle("");
      setUploadArtist("");
      setShowUpload(false);
      // Clear the input's own value too. Without this, re-picking the SAME file emits no change
      // event (the value is unchanged), so a retry after a failed upload silently selects nothing.
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      reloadTracks();
    } finally {
      setUploading(false);
    }

    if (uploaded.length > 0) {
      await runPipelineForMany(uploaded, failures, language);
    } else {
      setBatchTotal(0);
      setBatchLabel(null);
      setBatchFailures(failures);
    }
  };

  /**
   * Runs the full pipeline over several tracks, one after another.
   *
   * Shared by the multi-upload path and the "Generate lyrics for selected" button. Each track is
   * isolated: a failure is recorded against that track's name and the run continues, because the
   * alternative -- aborting a ten-song batch on song three -- wastes all the work still queued
   * behind it.
   */
  const runPipelineForMany = async (
    targets: { id: string; label: string }[],
    priorFailures: string[] = [],
    language?: string
  ) => {
    const failures = [...priorFailures];
    setBatchTotal(targets.length);
    setBatchDone(0);
    setProcessingError(null);

    for (const [i, target] of targets.entries()) {
      setBatchLabel(target.label);
      setProcessingTrackId(target.id);
      try {
        // Re-read real state per track rather than trusting a snapshot taken before the batch
        // started -- earlier tracks in this same run change what later ones still need.
        const current = await listTracks();
        const track = current.find((t) => t.track_id === target.id);
        if (!track) {
          throw new Error("track not found");
        }
        setProcessingStages(pendingStages(track));
        setProcessingDuration(track.duration_seconds);
        setProcessingStartedAt(Date.now());
        await runMissingPipelineStages(track, setProcessingStage, language);
      } catch (err) {
        failures.push(
          `${target.label}: ${err instanceof Error ? err.message : "processing failed"}`
        );
      }
      setBatchDone(i + 1);
      setProcessingStage(null);
    }

    setProcessingTrackId(null);
    setBatchLabel(null);
    setBatchTotal(0);
    setBatchFailures(failures);
    setSelectedIds(new Set());
    reloadTracks();
  };

  const handleGenerateSelected = async () => {
    if (tracks === null || selectedIds.size === 0) {
      return;
    }
    const selected = tracks.filter((t) => selectedIds.has(t.track_id));
    // Skip anything that already has lyrics. pendingStages() always ends with "packaging", so a
    // fully-processed track would otherwise be re-packaged for nothing -- observed live producing
    // a second karaoke_packages row per track. The button says "generate lyrics", so a track that
    // already has them is a no-op worth reporting rather than minutes of redundant GPU work.
    const needsWork = selected.filter((t) => !t.has_transcription);
    const skipped = selected.filter((t) => t.has_transcription);

    if (needsWork.length === 0) {
      setBatchFailures(
        skipped.map((t) => `${t.title ?? "Untitled"}: already has lyrics, nothing to do`)
      );
      setSelectedIds(new Set());
      return;
    }

    await runPipelineForMany(
      needsWork.map((t) => ({ id: t.track_id, label: t.title ?? "Untitled" })),
      skipped.map((t) => `${t.title ?? "Untitled"}: already has lyrics, skipped`)
    );
  };

  /** Ticks every track that has no lyrics yet -- the whole point of a bulk generate. */
  const selectAllMissingLyrics = () => {
    if (tracks === null) {
      return;
    }
    setSelectedIds(new Set(tracks.filter(needsLyrics).map((t) => t.track_id)));
  };

  const toggleSelected = (trackId: string) => {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(trackId)) {
        next.delete(trackId);
      } else {
        next.add(trackId);
      }
      return next;
    });
  };

  const handleToggleBookmark = async (trackId: string) => {
    setBusyTrackId(trackId);
    try {
      await toggleBookmark(trackId);
      reloadTracks();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bookmark failed.");
    } finally {
      setBusyTrackId(null);
    }
  };

  const handleDelete = async (trackId: string) => {
    if (!window.confirm("Delete this track? This can't be undone.")) {
      return;
    }
    setBusyTrackId(trackId);
    try {
      await deleteTrack(trackId);
      reloadTracks();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setBusyTrackId(null);
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      await refresh();
      router.push("/login");
    }
  };

  if (authLoading || user === null) {
    return (
      <main id="main">
        <p className="byline">Loading…</p>
      </main>
    );
  }

  const count = tracks?.length ?? 0;
  const bookmarkedCount = tracks?.filter((t) => t.bookmarked).length ?? 0;
  const withoutLyrics = tracks?.filter(needsLyrics).length ?? 0;

  return (
    <>
      <AppNav current="library">
        <button
          onClick={openFilePicker}
          aria-label="Upload track"
          className="btn btn-primary btn-small"
        >
          Upload
        </button>
      </AppNav>

      <main id="main">
        <div className="intro">
          <h1 className="mb-4">Your tracks</h1>
          <p className="byline">
            {count} track{count === 1 ? "" : "s"}, {bookmarkedCount} bookmarked. Signed in as{" "}
            <span className="wrap-anywhere">{user.email}</span>.{" "}
            <button onClick={() => void handleLogout()} className="underline underline-offset-4">
              Log out
            </button>
          </p>
        </div>

        {processingTrackId && (
          <div className="panel mt-8">
            {processingError ? (
              <div className="flex flex-wrap items-center justify-between gap-4">
                <p role="alert">{processingError}</p>
                <button
                  onClick={() => void runPipelineFor(processingTrackId)}
                  className="btn btn-small"
                >
                  Try again
                </button>
              </div>
            ) : (
              <>
                {batchTotal > 1 && (
                  <p className="byline mb-2">
                    Song {Math.min(batchDone + 1, batchTotal)} of {batchTotal}
                    {batchLabel && `, ${batchLabel}`}
                  </p>
                )}
                <PipelineProgress
                  stages={processingStages}
                  currentStage={processingStage}
                  trackDurationSeconds={processingDuration}
                  startedAt={processingStartedAt}
                />
              </>
            )}
          </div>
        )}

        {/* Per-song failures from a batch. Shown after the run rather than aborting it: one bad
            file in a batch of ten must not cost the other nine. */}
        {batchFailures.length > 0 && (
          <div role="alert" className="alert mt-6">
            <div className="flex items-start justify-between gap-4">
              <p className="font-medium">
                {batchFailures.length} song{batchFailures.length === 1 ? "" : "s"} could not be
                processed
              </p>
              <button onClick={() => setBatchFailures([])} className="btn btn-small btn-quiet">
                Dismiss
              </button>
            </div>
            <ul className="mt-1">
              {batchFailures.map((f) => (
                <li key={f} className="small">
                  {f}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Mounted unconditionally, outside the collapsible form -- see fileInputRef's note: the
            header button must be able to click it synchronously within its own user gesture. */}
        <input
          ref={fileInputRef}
          type="file"
          accept="audio/*"
          multiple
          onChange={(e) => selectFiles(Array.from(e.target.files ?? []))}
          className="hidden"
        />

        {showUpload && (
          <form
            onSubmit={(e) => void handleUpload(e)}
            className="panel intro mt-8 flex flex-col gap-5"
          >
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                selectFiles(Array.from(e.dataTransfer.files ?? []));
              }}
              className={dragActive ? "drop is-over" : "drop"}
            >
              {uploadFiles.length === 1 ? (
                <span className="font-medium">{uploadFiles[0].name}</span>
              ) : uploadFiles.length > 1 ? (
                <span className="font-medium">{uploadFiles.length} files selected</span>
              ) : (
                <>
                  Choose files<span className="text-muted"> or drag them here</span>
                </>
              )}
            </button>
            {uploadFiles.length > 1 ? (
              // A single Title box cannot name five different songs. With a batch, each track is
              // titled from its own filename instead -- the same rule the single-file path already
              // used as its default.
              <p className="note">
                {uploadFiles.length} songs selected. Each is titled from its filename.
              </p>
            ) : (
              <label className="field">
                <span>Title</span>
                <input
                  type="text"
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                  placeholder="Track title"
                  className="input"
                />
              </label>
            )}
            <label className="field">
              <span>Artist{uploadFiles.length > 1 && " (applied to all)"}</span>
              <input
                type="text"
                value={uploadArtist}
                onChange={(e) => setUploadArtist(e.target.value)}
                placeholder="Artist name"
                className="input"
              />
            </label>
            <label className="field">
              <span>Language{uploadFiles.length > 1 && " (applied to all)"}</span>
              <select
                value={uploadLanguage}
                onChange={(e) => setUploadLanguage(e.target.value)}
                className="input"
              >
                {TRANSCRIPTION_LANGUAGES.map(([code, label]) => (
                  <option key={code} value={code}>
                    {label}
                  </option>
                ))}
              </select>
              <span className="small">
                Auto-detect works well for English. For other languages, pick the language here. A
                wrong guess garbles the whole transcript.
              </span>
            </label>
            {uploadError && (
              <p role="alert" className="alert">
                {uploadError}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
              <button
                type="submit"
                disabled={uploadFiles.length === 0 || uploading}
                className="btn btn-primary"
              >
                {uploading
                  ? batchTotal > 1
                    ? `Uploading ${batchDone + 1} of ${batchTotal}...`
                    : "Uploading..."
                  : uploadFiles.length > 1
                    ? `Upload ${uploadFiles.length} songs`
                    : "Upload"}
              </button>
              <p className="small">
                Uploading records this statement from you: &ldquo;{UPLOAD_ATTESTATION}&rdquo;
              </p>
            </div>
          </form>
        )}

        {error && (
          <p role="alert" className="alert mt-6">
            {error}
          </p>
        )}

        {tracks === null ? (
          !error && <p className="byline mt-10">Loading tracks...</p>
        ) : tracks.length === 0 ? (
          <p className="byline mt-10">No tracks yet. Upload a recording you made to start.</p>
        ) : (
          <section aria-label="Tracks" className="panel mt-10 px-4! pb-3!">
            {/* Disabled while a run is in flight -- the backend serializes heavy jobs anyway, and
                starting a second batch mid-run would just pile up 409s. */}
            {(selectedIds.size > 0 || withoutLyrics > 0) && (
              <div className="mb-4 flex min-h-10 flex-wrap items-center gap-3 px-4">
                {selectedIds.size > 0 ? (
                  <>
                    <p>{selectedIds.size} selected</p>
                    <button
                      onClick={() => void handleGenerateSelected()}
                      disabled={processingTrackId !== null || uploading}
                      className="btn btn-primary btn-small"
                    >
                      Generate lyrics
                    </button>
                    <button
                      onClick={() => setSelectedIds(new Set())}
                      className="btn btn-small btn-quiet"
                    >
                      Clear
                    </button>
                  </>
                ) : (
                  <button onClick={selectAllMissingLyrics} className="btn btn-small">
                    Select {withoutLyrics} without lyrics
                  </button>
                )}
              </div>
            )}

            <ul className="tracks">
              {tracks.map((track) => {
                const title = track.title ?? "Untitled";
                const busy = busyTrackId === track.track_id;
                return (
                  <li key={track.track_id} className="track">
                    <input
                      type="checkbox"
                      checked={selectedIds.has(track.track_id)}
                      onChange={() => toggleSelected(track.track_id)}
                      aria-label={`Select ${title}`}
                    />
                    <div className="min-w-0">
                      <p className="truncate font-medium">{title}</p>
                      <p className="byline truncate text-[1rem]!">
                        {track.artist ?? "Unknown artist"}
                      </p>
                    </div>
                    <span className="num text-muted max-md:hidden">
                      {formatDuration(track.duration_seconds)}
                    </span>
                    <TrackChip track={track} />
                    <div className="track-actions flex items-center gap-2">
                      <Link href={`/tracks/${track.track_id}/play`} className="btn btn-small">
                        Open
                      </Link>
                      <button
                        onClick={() => void handleToggleBookmark(track.track_id)}
                        disabled={busy}
                        aria-pressed={track.bookmarked}
                        aria-label={`Bookmark ${title}`}
                        className="btn btn-icon"
                      >
                        <BookmarkIcon filled={track.bookmarked} />
                      </button>
                      <button
                        onClick={() => void handleDelete(track.track_id)}
                        disabled={busy}
                        aria-label={`Delete ${title}`}
                        className="btn btn-icon"
                      >
                        <TrashIcon />
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
      </main>
    </>
  );
}
