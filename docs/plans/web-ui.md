# Web UI Plan

**Goal:** Build M3, the [web UI](../specs/web-ui.md) for J1–J3, on the merged journey API.

**Constraints:** TypeScript and Vite without a UI framework, no third-party request, no place or label outside page memory, texts exactly as in the spec, no real feed data or contact address in Git, `check.py` within 60 seconds.

## Structure

| Path | Responsibility |
| --- | --- |
| `web/index.html` | The page without its data: heading, form, footer |
| `web/src/api.ts` | Response types, requests, failures as codes |
| `web/src/texts.ts` | Every text the spec fixes |
| `web/src/time.ts` | Japan time, whatever the device's time zone |
| `web/src/place-field.ts` | Stop search as an accessible combobox |
| `web/src/visits.ts` | Luggage and toilet stops |
| `web/src/result.ts` | Answer, timeline, other options |
| `web/src/sources.ts` | Footer notices, data versions, contact |
| `web/src/main.ts` | Form, the two states, history |
| `web/tests/` | Browser tests against the real API on synthetic feeds |
| `src/kyoshift/api/web.py` | Serve the built files and the contact address |

## Tasks

- [x] **M3.1 Serving.** The API process serves `web/dist` from `/` when it exists, with a strict content security policy; `/site.json` gives the contact from `KYOSHIFT_CONTACT`. The API is unchanged when nothing is built.
- [x] **M3.2 Input state.** J1–J3 can be entered; mistakes are named at their field.
- [x] **M3.3 Result state.** Answer, difference, timeline, other options, and every row of the text table.
- [x] **M3.4 Gate.** Formatting, types, browser and accessibility tests run in `check.py` and CI beside the Python checks.
- [x] **M3.5 Real data.** J1 from 京都駅 to 清水道 at 360 px, times compared with the API response.
