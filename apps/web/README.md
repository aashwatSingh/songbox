# SongBox website

The Next.js front end: the library, uploads, the lyrics editor and the karaoke player. The
[main README](../../README.md#running-it-locally) explains how to start it together with the API.

```bash
npm install
npm run dev
```

| Folder | What's in it |
| --- | --- |
| `app/` | The pages |
| `components/` | Shared parts: the navigation, the background and the progress bar |
| `lib/` | API calls, playback, lyric lines and microphone scoring |
| `public/` | The audio worklets for pitch detection and changing the key or tempo |

Before pushing, run `npm run lint`, `npx tsc --noEmit` and `npm test`.
