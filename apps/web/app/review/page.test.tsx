import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import ReviewPage from "./page";

vi.mock("@/lib/api", () => ({
  listReviewQueue: vi.fn(async () => [
    {
      track_id: "t1",
      status: "pending_review",
      match_id: "m1",
      resolution: "held",
      matched_release: "A Commercial Release",
      lane: "A",
      attestation_text: "I made this recording",
      user_id: "u1",
      uploaded_at: "2026-09-01T12:00:00Z",
      title: "Golden Hour",
      artist: null,
    },
  ]),
}));

// Stable across renders, like the real context: the page reloads whenever `user` changes.
vi.mock("@/lib/AuthContext", () => {
  const value = { user: { email: "demo@example.com" }, loading: false };
  return { useAuth: () => value };
});

vi.mock("next/navigation", () => {
  const router = { push: vi.fn() };
  return { useRouter: () => router };
});

test("shows a held track without letting its uploader approve it", async () => {
  render(<ReviewPage />);

  expect(await screen.findByText("Golden Hour")).toBeTruthy();
  expect(screen.getByText("A Commercial Release")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});
