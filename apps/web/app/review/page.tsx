"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AppNav } from "@/components/Nav";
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
      <main id="main">
        <p className="byline">Loading…</p>
      </main>
    );
  }

  return (
    <>
      <AppNav current="review" />
      <main id="main">
        <div className="intro">
          <h1 className="mb-5">On hold</h1>
          <p className="lede">
            These uploads are waiting for an administrator to review them. They can&rsquo;t be
            turned into karaoke tracks before that. You can delete them from your library.
          </p>
        </div>

        {error && (
          <p role="alert" className="alert mt-8">
            {error}
          </p>
        )}

        {items === null ? (
          !error && <p className="byline mt-10">Loading…</p>
        ) : items.length === 0 ? (
          <p className="byline mt-10">Nothing is waiting for review.</p>
        ) : (
          <ul className="mt-10 flex flex-col gap-5">
            {items.map((item) => (
              <li key={item.track_id} className="panel">
                <h2 className="text-[1.6rem]">{item.title ?? "Untitled"}</h2>
                <p className="byline mb-4">{item.artist ?? "Unknown artist"}</p>
                <dl className="facts">
                  <div>
                    <dt>Matched release</dt>
                    <dd>{item.matched_release ?? "None. The rights check couldn\u2019t be finished."}</dd>
                  </div>
                  <div>
                    <dt>Uploaded</dt>
                    <dd className="num">{formatUploaded(item.uploaded_at)}</dd>
                  </div>
                  <div>
                    <dt>Your statement</dt>
                    <dd>&ldquo;{item.attestation_text}&rdquo;</dd>
                  </div>
                </dl>
              </li>
            ))}
          </ul>
        )}
      </main>
    </>
  );
}
