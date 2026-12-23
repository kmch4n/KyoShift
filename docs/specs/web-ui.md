# Web UI

Status: accepted by the user on 2026-12-23; being implemented as M3. Implements J1–J3 of the [product spec](product.md) on the [journey API](journey-planning.md). Visual design uses the `hallmark` skill.

## The one thing to get right

A visitor standing in Kyoto Station with a suitcase, holding a phone in one hand, should learn within a minute: **"If I drop my bags first, I arrive at 11:42, 38 minutes later than going straight there. My bus leaves at 10:58."** Everything else on the page serves that sentence.

## Screens

One page with two states. No accounts, no onboarding.

```text
 INPUT                              RESULT
 ┌──────────────────────────┐      ┌──────────────────────────┐
 │ 出発   京都駅（地下鉄）    │      │ 11:42 着  寄り道で +38分   │
 │ 寄り道 ＋荷物 ＋トイレ      │      │ 10:20 発・乗車1回          │
 │   荷物預かり 京都駅前 30分  │      │ ●10:20 京都駅 を出る       │
 │ 行き先 清水道              │      │ ┆ 徒歩 4分（推定）         │
 │ (今すぐ)(出発)(到着)       │      │ ■10:24 荷物預かり 30分     │
 │ [ 移動案を調べる ]         │      │ ●10:58 京都駅前 D1のりば   │
 └──────────────────────────┘      │ ┃ 206 系統                │
                                   │ ●11:14 清水道             │
                                   │ ほかの案 11:49 着 …        │
                                   └──────────────────────────┘
```

Times in the sketch are illustrative.

- **Places** are chosen from stop and station search. Results show the mode and, when names repeat, the platform labels. Free text is never sent as a place.
- **Luggage** asks for the nearest stop, an optional name, and the total minutes away from the stop including the walk both ways. The field explains this in one line.
- **Toilet** lists public toilets near a chosen stop, with published opening text and equipment. Unknown equipment reads 不明, never なし.
- **Comparison** with the direct trip is requested whenever a visit exists. If either has no option, no difference is shown.
- **Editing** returns to the input with everything kept. The browser's back button does the same.

## Words that must be exact

| Situation | Text |
| --- | --- |
| Walking time | 徒歩 約n分（直線距離からの推定） |
| Any timetable result | 時刻表に基づく予定です。遅れや運休は反映していません |
| `next_service_day` | 今夜の運行は終了しています。次の始発以降の案です |
| No option, data valid | この条件で乗れる便は見つかりませんでした |
| `service_date_not_covered` | この日の時刻表データがありません（対応期間 …） |
| `transit_data_unavailable` | 時刻表データを利用できません。便がないという意味ではありません |
| `search_too_large` | 条件が複雑なため調べきれませんでした。寄り道を減らすか、時刻を変えてお試しください |
| `busy`, `rate_limited` | 混み合っています。少し待ってからもう一度お試しください |

The footer shows the Public Transportation Open Data Center notice, feed versions, validity and retrieval time, the Kyoto City attribution, and the contact address. The address is the one the user named, read from local configuration rather than written in this public repository.

## Quality

- Designed at 360 px first; usable to 1440 px. Touch targets at least 44 px.
- WCAG 2.2 AA: keyboard operation, visible focus, labelled fields, results announced, no meaning by color alone, `prefers-reduced-motion` respected.
- Entered places and labels stay in page memory, out of the address, the browser history and the page title. No analytics, cookies or third-party requests.
- Loading, empty, error and offline states are designed, not defaults.

## Technology

**TypeScript with Vite and no UI framework**, built to static files that the API process serves from the same origin. Two states and one form do not need a framework, and one origin avoids CORS and a second server.

| Alternative | Why not |
| --- | --- |
| React or similar | Familiar, but more code and dependencies than two states need. Reconsider if a map or saved trips arrive |
| Server-rendered HTML | Smallest, but place search and in-place editing would feel slow |

## Acceptance

- Browser tests against synthetic feeds cover J1, J2, J3, every row of the text table, back navigation, and keyboard-only use.
- An automated accessibility check reports no serious issue in either state, in light and dark themes.
- On the real feeds, J1 from 京都駅 to 清水道 can be completed on a 360 px screen, and each displayed time matches the API response.

## Decisions

Made by the user: `hallmark` for visual design, the product name **KyoShift**, the contact address, and the scope and wording above.

Made while building:

- The Wayfind theme from `hallmark`: station signs in cool grey, near-black and amber, square 2 px borders. Its typeface is bundled, so the page makes no third-party request.
- The comparison is left out when the origin and destination are the same, because there is no direct trip to compare with.
- Four texts the table did not foresee: `adjacent_service_day_not_covered`, `place_not_found`, no connection, and any other failure. They are listed with the approved ones in `web/src/texts.ts`.
