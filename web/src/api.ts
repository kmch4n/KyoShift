/** The parts of the API this page uses; see docs/specs/data-api.md. */

export interface StopGroup {
    id: string;
    name: string;
    mode: "bus" | "subway" | "other";
    coordinates: { latitude: number; longitude: number };
    platforms: { id: string; label: string | null }[];
}

export interface Toilet {
    id: string;
    name: string;
    hours_text: string | null;
    /** What is not listed is unknown. */
    features: Partial<
        Record<"baby_support" | "ostomate" | "wheelchair_toilet", boolean>
    >;
    distance_m: number;
}

export interface Platform {
    name: string;
    label: string | null;
    feed_id: string;
}

interface Timed {
    departure: string;
    arrival: string;
}

export type Leg = Timed &
    (
        | {
              type: "ride";
              route_name: string;
              headsign: string | null;
              board: Platform;
              alight: Platform;
          }
        | {
              type: "walk";
              minutes: number;
              start: Platform | null;
              end: Platform | null;
          }
        | { type: "wait" }
        | { type: "visit"; visit: number; label: string | null; minutes: number }
    );

export interface Option extends Timed {
    total_minutes: number;
    rides: number;
    warnings: string[];
    legs: Leg[];
}

export interface Journeys {
    options: Option[];
    warnings: string[];
}

export interface Source {
    source: {
        id: string;
        title: string;
        url: string;
        license_name: string | null;
        license_url: string | null;
        updated_on: string | null;
        retrieved_at: string | null;
        attribution: string;
        notices: string[];
    };
    feed: {
        version: string | null;
        valid_from: string | null;
        valid_to: string | null;
        usable_until: string | null;
    } | null;
}

export type PlaceInput = { stop_group_id: string } | { place_id: string };

export interface JourneyRequest {
    origin: PlaceInput;
    visits: { place: PlaceInput; minutes: number; label?: string }[];
    destination: PlaceInput;
    time: { depart_after: string } | { arrive_by: string };
    limit: number;
}

/** A failed request. `code` is the API's code, "offline" or "failed". */
export class Failure extends Error {
    constructor(
        readonly code: string,
        readonly detail: Record<string, string> = {},
    ) {
        super(code);
    }
}

const TIMEOUT_MS = 30_000;

/** Fetch JSON. Only the caller's own cancellation is passed on as it is. */
async function load(path: string, init: RequestInit): Promise<[Response, unknown]> {
    // AbortSignal.any would be shorter, but phones from early 2024 lack it.
    const stop = new AbortController();
    const cancel = (): void => stop.abort();
    let late = false;
    const timer = window.setTimeout(() => {
        late = true;
        cancel();
    }, TIMEOUT_MS);
    init.signal?.addEventListener("abort", cancel);
    let response: Response | null = null;
    try {
        response = await fetch(path, { ...init, signal: stop.signal });
        return [response, await response.json()];
    } catch (error) {
        if (init.signal?.aborted) throw error;
        throw new Failure(late || response ? "failed" : "offline");
    } finally {
        window.clearTimeout(timer);
        init.signal?.removeEventListener("abort", cancel);
    }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    const [response, body] = await load(path, init);
    if (response.ok) return body as T;
    const detail = (body as { detail?: { code?: unknown } } | null)?.detail;
    if (typeof detail?.code !== "string") throw new Failure("failed");
    throw new Failure(detail.code, detail as Record<string, string>);
}

export async function findStops(q: string, signal: AbortSignal): Promise<StopGroup[]> {
    const query = new URLSearchParams({ q, limit: "20" });
    return (await call<{ data: StopGroup[] }>(`/v1/stops?${query}`, { signal })).data;
}

export async function toiletsNear(
    stop: StopGroup,
    signal: AbortSignal,
): Promise<Toilet[]> {
    const query = new URLSearchParams({
        category: "toilet",
        source: "kyoto-city-toilets",
        lat: String(stop.coordinates.latitude),
        lon: String(stop.coordinates.longitude),
        radius_m: "1000",
        limit: "20",
    });
    return (await call<{ data: Toilet[] }>(`/v1/places?${query}`, { signal })).data;
}

export function findJourneys(
    request: JourneyRequest,
    signal: AbortSignal,
): Promise<Journeys> {
    return call<Journeys>("/v1/journeys", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
        signal,
    });
}

export async function loadSources(): Promise<Source[]> {
    return (await call<{ data: Source[] }>("/v1/sources")).data;
}

export async function loadContact(): Promise<string | null> {
    return (await call<{ contact: string | null }>("/site.json")).contact;
}
