"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { listReviewQueue, type ReviewQueueItem } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";

function formatUploaded(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

export default function ReviewPage() {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const [items, setItems] = useState<ReviewQueueItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && user === null) {
      router.push("/login");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    if (user === null) {
      return;
    }
    listReviewQueue()
      .then(setItems)
      .catch((err: Error) => setError(`Could not load your held tracks: ${err.message}`));
  }, [user]);

  if (authLoading || user === null) {
    return (
      <main className="min-h-screen flex items-center justify-center">
        <p className="text-muted">Loading...</p>
      </main>
    );
  }

  return (
    <div className="min-h-screen">
      <header className="flex items-center justify-between px-8 py-5 border-b border-surface-border">
        <span className="text-xl font-bold tracking-tight">SongBox</span>
        <nav className="flex items-center gap-6">
          <Link href="/tracks" className="text-sm font-medium text-muted hover:text-foreground">
            Library
          </Link>
          <Link href="/review" className="text-sm font-medium text-accent">
            Review
          </Link>
        </nav>
        <span className="text-sm text-muted">{user.email}</span>
      </header>

      <main className="max-w-4xl mx-auto px-8 py-10">
        <h1 className="text-4xl font-bold tracking-tight">Rights review</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted">
          These uploads are on hold until an administrator reviews them. They can&apos;t be
          turned into karaoke tracks before that. You can delete them from your library.
        </p>

        {error && <p className="mt-6 text-red-400 text-sm">{error}</p>}

        {items === null ? (
          <p className="mt-8 text-muted">Loading…</p>
        ) : items.length === 0 ? (
          <p className="mt-8 text-muted">Nothing is waiting for review.</p>
        ) : (
          <ul className="mt-8 flex flex-col gap-4">
            {items.map((item) => (
              <li
                key={item.track_id}
                className="rounded-lg border border-surface-border bg-surface p-5"
              >
                <p className="font-semibold">{item.title ?? "Untitled"}</p>
                <p className="text-sm text-muted">{item.artist ?? "Unknown artist"}</p>
                <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                  <dt className="text-muted">Matched release</dt>
                  <dd>{item.matched_release ?? "none (lookup did not return a match)"}</dd>
                  <dt className="text-muted">Uploaded</dt>
                  <dd>{formatUploaded(item.uploaded_at)}</dd>
                  <dt className="text-muted">Your statement</dt>
                  <dd className="break-words">{item.attestation_text}</dd>
                </dl>
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}
