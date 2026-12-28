# Public Hosting

Status: public at https://kyoshift.kmchan.jp since 2026-12-23, approved by the user after the security review.

## Needs

- Publicly usable free of charge from submission until 2027-03-12, per the [contest conditions](product.md#contest-conditions).
- One Python process, about 375 MB of memory with both feeds loaded (461 MB in a load test), and usually 7–9 seconds to start (up to 12 when the server is busy).
- Feeds copied to the host privately. They are never in the image, the repository or a public bucket.
- The built page, `web/dist`, made on the development machine. The host needs no Node.
- Bicycle counts and the forecast, fetched every five minutes by a second unit.
- The contact address in `KYOSHIFT_CONTACT`, set only on the host.
- HTTPS, because browsers restrict features and users expect it.

## Shape

KyoShift is published from the existing Ubuntu server in the same way as KCB API:

- A systemd service runs the application on a loopback port of its own and restarts it after a failure or reboot.
- The server's existing Apache terminates HTTPS on a subdomain and forwards to that port.
- Cloudflare stands in front, as for the server's other sites. It adds an analytics script to pages, which the page's content policy blocks.
- A [second unit](../hosting/kyoshift-live.service), started by a [timer](../hosting/kyoshift-live.timer), fetches live data into `/srv/kyoshift/live`. The application itself has no outgoing network. The second unit has one, but may write only that folder and may not read the feeds. It holds no token.
- KCB API, its service, port and site configuration are not changed.

This needs no new machine, account or payment. The server's connection and power become the contest's uptime, so a small rented server stays the fallback; the application would be the same there.

| Step | Who |
| --- | --- |
| Subdomain, its DNS record and certificate | User, by hand |
| [Service unit](../hosting/kyoshift.service) and [Apache site](../hosting/apache-site.conf), prepared for review | Developer |
| [Installing them and going public](../hosting/install.md) | Only after the user approves the deployment |

The unit runs as a temporary account that cannot read home directories, so the application is installed under `/srv/kyoshift/app` with the system Python and the feeds are copied to `/srv/kyoshift/gtfs`, where only root and the service's group can read them.

## Before anything is public

- API documentation pages off or [behind a key](connected-data.md#description-page), cross-origin requests refused, request size and rate limits on, and errors without internal detail. See [limits](#limits).
- The process has read-only access to its files and feeds and holds no token of others. The token stays on the machine that updates the feeds.
- Dependencies checked for known vulnerabilities, and an independent security review.
- Logs without places, labels or full IP addresses, kept 14 days.
- A restart brings the service back by itself. An external check reports when the page or the timetable data becomes unavailable, or the forecast is out of date, which also shows a stopped timer within a day. A missing bicycle provider is not reported: the answer itself says `stale`.

## Limits

The application applies these itself, so they hold whatever stands in front of it.

| Case | Answer |
| --- | --- |
| Data asked for by a page of another site, told by `Sec-Fetch-Site` or `Origin` | 403 `other_origin` |
| More than 20 journey requests at once from one address, then more than one every 4 seconds. A search on the page takes one or two. | 429 `rate_limited` with `Retry-After` |
| More than 60 other data requests at once, then more than 2 a second | the same |
| A body over 16 KB | 413 `request_too_large` |
| A fault in the application | 500 `internal_error`; the log gets the kind and place of the fault, not its message, which may quote the traveller |
| `/docs`, `/openapi.json` without the right key; they count as data requests | 401 `key_required`, or 404 when no `KYOSHIFT_DOCS_KEY` is set |

An address is an IPv4 address or an IPv6 /64 network, kept in memory only, for the 10,000 most recent. People behind one address, such as a school or a mobile carrier, share an allowance. The page and `/health` are not limited. A few addresses together can still keep the search `busy`; and many wide place searches slow every answer to about a second. The rest of the site stays usable, and a rule at Cloudflare is the next step if it happens. A program that is not a browser can still ask within the limits; that cannot be told apart from the page.

Before each release, `uvx pip-audit` on the exported lock and `pnpm --dir web audit` must report nothing. Both were clear on 2026-12-23.

## Feed updates

The license requires an update within one week of a notice. The catalog is checked twice a week by hand, because its pages give no date a program could read; [other sources](../data-updates.md) are checked automatically. An update is validated and accepted on the development machine, then copied and the process restarted. Bus and subway data end on 2027-03-31; subway use ends on 2027-03-12, the last contest day.

## After 2027-03-12

Take the public site down or remove the subway, and delete the subway data. This is a user decision made before that date.
