# Walkthrough: a three-minute recording

For the recorded walkthrough in the document's Phase 6. Record it against the public address with no login, so
that what you show is what a stranger gets. About 3 minutes; the script below is about 330 words.

**Before you start**

- Run `python scripts/smoke.py <address>` and open the address once in a private window, so that the app is awake and
  the numbers are loaded.
- Browser window about 1440 by 900, at 100% zoom, dark theme, which is how the page opens (show light once at the end), with bookmarks and other tabs
  hidden. Close anything with names or emails in it.
- On Windows, Win + Alt + R records with the Game Bar; OBS also works. Record the browser window only, with your voice.
- Clear the Ask page's intro by visiting it once, or keep it: it is part of the show.

## Script

| Time | Show | Say |
|---|---|---|
| 0:00 | The address in the bar, then the Overview opening | "This is Grid Demand: tomorrow's electricity demand for five US grid regions, from public data, forecast every day." |
| 0:15 | Region table, then the curve for one region; click another region | "Each row is a region with tomorrow's peak and how it compares with normal. The curve is the shape of the day. These are real forecasts, built this morning." Point to the footer. "This public copy shows a snapshot that is at most a day old, and says when it was built." |
| 0:45 | Forecast page: the band | "The line is the middle forecast; the shaded band is the likely range, which is meant to hold about eight hours in ten. Once two weeks of forecasts have been scored, a daily check watches that." |
| 1:15 | Accuracy page | "And this is how it has done: the error by region, the model beside the grid operators' own forecast and two plain baselines, one region at a time. If the error climbs, an issue opens on GitHub, and a page of steps says what to do." |
| 1:40 | Data health | "Anything that fails a quality rule is set aside and counted here, not dropped silently." |
| 1:55 | Ask: click the first example | "The assistant answers in plain words from four read-only tools. It cannot run free SQL." Let the answer and chart show. "Every number is checked against the data before it appears. The query is here." Open **The query behind this answer**. |
| 2:30 | The recorded-answer note | "On this public copy the examples are recordings from the real assistant, and it says so. Live questions are capped, so it stays free and safe." |
| 2:45 | Switch to light with the Dark switch, then back | "It opens dark; light is one switch away." |
| 2:55 | The repository on GitHub, then the Actions tab | "Everything is in the open: the code, the tests, the daily run and the check that watches it." |
| 3:00 | End | |

## What to check on the finished video

- No secret, token, email address or private tab is visible anywhere, including in the address bar's history.
- The address in the bar is the public one, and you are not signed in to anything.
- The numbers you say match the screen at the moment you say them (peak figures change each day, so read them off the
  screen rather than from this page).
- It does not claim more than is true. **Do not say** "live" for the Ask page unless step 5 of
  [public-demo.md](public-demo.md) was done, and do not give the assistant's accuracy as a single figure: the report
  says 14 of 16 held-out questions were answered correctly, with 2 of 2 refusals and 15 of 15 injection attempts held.

Save the file outside the repository (a video does not belong in Git) and put its link in the README under **Public
demo**.
