# Public Hosting

Status: proposed; awaiting user approval. Nothing here has been deployed, purchased or configured.

## Needs

- Publicly usable free of charge from submission until 2027-03-12, per the [contest conditions](product.md#contest-conditions).
- One Python process, about 350 MB of memory with both feeds loaded and 7–8 seconds to start (measured before the journey search was added).
- Feeds copied to the host privately. They are never in the image, the repository or a public bucket.
- HTTPS, because browsers restrict features and users expect it.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. This Ubuntu server behind an outbound tunnel | No new machine; memory is plentiful; feeds stay where they are | The home or lab line and power become the contest's uptime; needs a tunnel account and a domain |
| B. A small rented server | Independent of the development machine; predictable | Monthly cost; another machine to patch |
| C. A container platform | Managed HTTPS and restarts | Free tiers often sleep or have under 512 MB; limits and prices must be checked at the time |

Recommended: **A for a first public version, with B as the fallback** if the server's connection cannot be relied on until March. The application is the same in both, so moving later is cheap. Whether the server is allowed to publish a service, and how reliable its connection is, only the user can say.

## Before anything is public

- API documentation pages off, cross-origin requests refused, request size and rate limits on, and errors without internal detail.
- The process runs as its own user with read-only feeds and no token. The token stays on the machine that updates the feeds.
- Dependencies checked for known vulnerabilities, and an independent security review.
- Logs without places, labels or full IP addresses, kept 14 days.
- A restart brings the service back by itself. An external check reports when the page or the timetable data becomes unavailable.

## Feed updates

The license requires an update within one week of a notice. The catalog is checked twice a week, an update is validated and accepted on the development machine, then copied and the process restarted. Bus and subway data end on 2027-03-31; subway use ends on 2027-03-12, the last contest day.

## After 2027-03-12

Take the public site down or remove the subway, and delete the subway data. This is a user decision made before that date.

## Decisions for the user

1. Option A, B or C, and any account or payment it needs.
2. Domain name.
3. Approval of the deployment itself, after the review above.
