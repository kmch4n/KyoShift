# Public Hosting

Status: the user chose the host and shape on 2026-12-22. Nothing has been deployed or configured, and the deployment itself still needs approval after the review below.

## Needs

- Publicly usable free of charge from submission until 2027-03-12, per the [contest conditions](product.md#contest-conditions).
- One Python process, about 350 MB of memory with both feeds loaded and 7–8 seconds to start (measured before the journey search was added).
- Feeds copied to the host privately. They are never in the image, the repository or a public bucket.
- HTTPS, because browsers restrict features and users expect it.

## Shape

KyoShift is published from the existing Ubuntu server in the same way as KCB API:

- A systemd service runs the application on a loopback port of its own and restarts it after a failure or reboot.
- The server's existing Apache terminates HTTPS on a subdomain and forwards to that port.
- KCB API, its service, port and site configuration are not changed.

This needs no new machine, account or payment. The server's connection and power become the contest's uptime, so a small rented server stays the fallback; the application would be the same there.

| Step | Who |
| --- | --- |
| Subdomain, its DNS record and certificate | User, by hand |
| Service unit and Apache site file, prepared for review | Developer |
| Installing them and going public | Only after the user approves the deployment |

## Before anything is public

- API documentation pages off, cross-origin requests refused, request size and rate limits on, and errors without internal detail.
- The process has read-only access to its files and feeds and holds no token. The token stays on the machine that updates the feeds.
- Dependencies checked for known vulnerabilities, and an independent security review.
- Logs without places, labels or full IP addresses, kept 14 days.
- A restart brings the service back by itself. An external check reports when the page or the timetable data becomes unavailable.

## Feed updates

The license requires an update within one week of a notice. The catalog is checked twice a week, an update is validated and accepted on the development machine, then copied and the process restarted. Bus and subway data end on 2027-03-31; subway use ends on 2027-03-12, the last contest day.

## After 2027-03-12

Take the public site down or remove the subway, and delete the subway data. This is a user decision made before that date.

## Open

1. The subdomain name, once the user has created it.
2. Approval of the deployment, after the review above.
