# API Foundation Direction

Status: accepted development direction. Initial endpoints and source coverage are implemented; see [data API](data-api.md) and [sources](data-sources.md) for the current scope. The MVP is defined in [product](product.md), [transit data](transit-data.md), [journey planning](journey-planning.md) and [harness](harness.md); where they differ from this page, they win.

## Goal and scope

Build KyoShift as a reusable Kyoto mobility API integrating transit, luggage storage, facilities, and tourism crowd forecasts, subject to source availability and reuse conditions. The final challenge entry is an application using this foundation; delivering an MCP server alone is not the product goal.

- Develop the API foundation before the Web UI. Mobile applications and MCP are future consumers of the same capabilities.
- Support multiple use cases instead of restricting the API to one screen or luggage-storage journey. Use representative journeys to validate contracts and results.
- Keep ingestion, normalized data, search/planning logic, and HTTP delivery separate within this repository. Do not split services or repositories prematurely.
- Read transit feeds directly, not through KCB API. Source-specific limitations must remain visible after normalization.
- Further source coverage, journey endpoints, walking-time calculation, storage, public-client authentication, and UI details remain unresolved. This direction does not authorize speculative data claims or production deployment.

## Responsibility boundaries

| Layer | Responsibility |
| --- | --- |
| Source adapters | Acquire and update authorized data; isolate source-specific formats and failures. |
| Common data models | Represent coordinates, opening hours, equipment, provenance, freshness, and unknown values consistently. |
| Search and planning | Provide reusable nearby/filtered search and combine facility stops with transit timing where supported. |
| API | Expose documented inputs, outputs, and errors usable without a Web UI or MCP session. |

Keep domain logic independent of HTTP and MCP so future clients can reuse it. Avoid abstractions that have no current data or contract requirement.

## Development order

1. Establish the Python/uv environment and shared local/CI verification command.
2. Verify source access and define initial coverage, common models, and API contracts with request/response examples.
3. Implement source adapters, normalization, search/planning capabilities, and API delivery.
4. Confirm API acceptance using fixtures, contract tests, and explicitly invoked live integration checks where available.
5. Begin Web UI development against the verified API. Consider mobile and MCP integrations later.

API-first sequencing reduces planned switching between API and UI work; it does not guarantee that contracts will never change.

## API-phase acceptance

- Each implemented capability has a documented contract, acceptance criteria, representative request/response examples, and automated tests independent of the UI and live services.
- Collectively validate multiple supported journeys, including luggage storage followed by transit, a facility stop before boarding, and arrival-time comparison using crowd forecasts when licensed data is available. Unavailable sources are explicitly deferred rather than fabricated.
- Verify missing/stale data, source failures, invalid inputs, and relevant time boundaries. Preserve distinctions between measured data, timetable estimates, forecasts, and unknowns.
- API responses expose the provenance, update information, and uncertainty relevant to their results. Unknown availability or opening hours must not become an affirmative guarantee.
- Required local and CI checks pass for the implementation being accepted. API functionality can be exercised directly without building a Web UI.
