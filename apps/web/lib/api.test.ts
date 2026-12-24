import { afterEach, describe, expect, test, vi } from "vitest";

import { uploadTrack } from "@/lib/api";

const FILE = new File(["audio"], "song.wav", { type: "audio/wav" });

function captureUpload(): () => FormData {
  const fetchMock = vi.fn<typeof fetch>(async () =>
    Response.json({ track_id: "t1", status: "passed", reason: "" }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return () => fetchMock.mock.calls[0][1]?.body as FormData;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("uploadTrack", () => {
  // The server stores this on the track, which is the only reason "Transcribe again" in the player
  // can use the right language: that button has no language of its own to send.
  test("sends the chosen language with the upload", async () => {
    const sent = captureUpload();

    await uploadTrack(FILE, "mine", "Title", "Artist", "hi");

    expect(sent().get("language")).toBe("hi");
  });

  test("sends no language for auto-detect", async () => {
    const sent = captureUpload();

    await uploadTrack(FILE, "mine", "Title", "Artist", "");

    expect(sent().has("language")).toBe(false);
  });
});
