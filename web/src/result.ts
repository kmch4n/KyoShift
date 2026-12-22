import type { Journeys, Leg, Option, Platform } from "./api.ts";
import { h } from "./dom.ts";
import {
    ADJACENT_DAY,
    NEXT_SERVICE_DAY,
    NO_OPTION,
    TIMETABLE,
    walkText,
} from "./texts.ts";
import { clock, dayMark, minutesBetween, shortDate } from "./time.ts";
import type { Errand } from "./visits.ts";

export interface Trip {
    origin: string;
    destination: string;
    errands: Errand[];
    asked: string;
    arriveBy: boolean;
}

function time(iso: string, trip: Trip): HTMLElement {
    const mark = dayMark(iso, trip.asked);
    return h(
        "time",
        { datetime: iso },
        mark && h("span", { class: "day" }, mark),
        h("b", {}, clock(iso)),
    );
}

function platform(stop: Platform): string {
    const name =
        stop.feed_id === "kyoto-city-subway"
            ? `${stop.name.replace(/駅$/, "")}駅`
            : stop.name;
    if (!stop.label) return name;
    return `${name} ${stop.label}${/^\d+$/.test(stop.label) ? "番" : ""}のりば`;
}

function toward(headsign: string): string {
    return /(方面|行き?)$/.test(headsign) ? headsign : `${headsign} 方面`;
}

function step(
    kind: string,
    leg: Leg,
    trip: Trip,
    ...body: (Node | string | null)[]
): HTMLElement {
    return h(
        "li",
        { class: `step step--${kind}` },
        time(leg.departure, trip),
        h("div", { class: "step__body" }, ...body),
    );
}

export function timeline(option: Option, trip: Trip): HTMLElement {
    let visited = 0;
    const steps = option.legs.map((leg, index) => {
        const next = trip.errands[visited]?.placeName ?? trip.destination;
        switch (leg.type) {
            case "ride":
                return step(
                    "ride",
                    leg,
                    trip,
                    h("p", { class: "step__main" }, platform(leg.board)),
                    h("p", { class: "line" }, leg.route_name.normalize("NFKC")),
                    leg.headsign
                        ? h("p", { class: "step__more" }, toward(leg.headsign))
                        : null,
                    h(
                        "p",
                        { class: "step__off" },
                        time(leg.arrival, trip),
                        ` ${platform(leg.alight)}で降りる`,
                    ),
                );
            case "walk":
                return step(
                    "walk",
                    leg,
                    trip,
                    h("p", {}, walkText(leg.minutes)),
                    h(
                        "p",
                        { class: "step__more" },
                        `${index ? "" : `${trip.origin}から`}${leg.end ? platform(leg.end) : next}へ`,
                    ),
                );
            case "visit": {
                const errand = trip.errands[leg.visit];
                visited = leg.visit + 1;
                return step(
                    "visit",
                    leg,
                    trip,
                    h("p", { class: "step__main" }, errand?.label ?? "寄り道"),
                    h(
                        "p",
                        { class: "step__more" },
                        `${leg.minutes}分、`,
                        time(leg.arrival, trip),
                        "まで",
                    ),
                    errand?.note ? h("p", { class: "step__more" }, errand.note) : null,
                );
            }
            case "wait":
                return step(
                    "wait",
                    leg,
                    trip,
                    h("p", {}, `待ち ${minutesBetween(leg.departure, leg.arrival)}分`),
                );
        }
    });
    return h(
        "ol",
        { class: "timeline" },
        ...steps,
        h(
            "li",
            { class: "step step--end" },
            time(option.arrival, trip),
            h(
                "div",
                { class: "step__body" },
                h("p", { class: "step__main" }, `${trip.destination}に到着`),
            ),
        ),
    );
}

function rides(option: Option): string {
    return option.rides ? `乗車${option.rides}回` : "徒歩のみ";
}

/** What the errands cost against going directly, in the traveller's own terms. */
function cost(option: Option, direct: Option, trip: Trip): HTMLElement[] {
    const minutes = trip.arriveBy
        ? minutesBetween(option.departure, direct.departure)
        : minutesBetween(direct.arrival, option.arrival);
    const text =
        minutes === 0
            ? "寄り道しても時刻は同じ"
            : minutes < 0
              ? `直接行くより${-minutes}分${trip.arriveBy ? "遅く出られる" : "早く着く"}`
              : `寄り道で${trip.arriveBy ? ` ${minutes}分早く出発` : ` +${minutes}分`}`;
    return [
        h("p", { class: "cost__sum" }, text),
        h(
            "p",
            {},
            "直接行くと ",
            time(trip.arriveBy ? direct.departure : direct.arrival, trip),
            trip.arriveBy ? " 発" : " 着",
        ),
    ];
}

function warnings(option: Option): Node[] {
    return option.warnings.includes("next_service_day")
        ? [h("p", { class: "notice" }, NEXT_SERVICE_DAY)]
        : [];
}

/** Filled in when the direct trip is known, or removed when there is none. */
function comparison(
    option: Option,
    direct: Promise<Option | null>,
    trip: Trip,
): HTMLElement {
    const waiting = h("p", {}, "直接行く場合と比べています");
    const slot = h("div", { class: "cost", role: "status" }, waiting);
    void direct.then((found) =>
        found ? slot.replaceChildren(...cost(option, found, trip)) : slot.remove(),
    );
    return slot;
}

function answer(
    option: Option,
    direct: Promise<Option | null> | null,
    trip: Trip,
): HTMLElement {
    const main = trip.arriveBy ? option.departure : option.arrival;
    const other = trip.arriveBy ? option.arrival : option.departure;
    return h(
        "div",
        { class: "plate" },
        h("p", { class: "plate__date" }, shortDate(main)),
        h(
            "p",
            { class: "plate__time" },
            h("time", { datetime: main }, clock(main)),
            h("span", {}, trip.arriveBy ? "発" : "着"),
        ),
        h(
            "p",
            { class: "plate__facts" },
            time(other, trip),
            trip.arriveBy ? " 着、" : " 発、",
            `${option.total_minutes}分、${rides(option)}`,
        ),
        direct && comparison(option, direct, trip),
    );
}

function another(option: Option, trip: Trip): HTMLElement {
    const [first, second] = trip.arriveBy
        ? [
              [option.departure, "発"],
              [option.arrival, "着"],
          ]
        : [
              [option.arrival, "着"],
              [option.departure, "発"],
          ];
    return h(
        "li",
        {},
        h(
            "details",
            {},
            h(
                "summary",
                {},
                h("span", { class: "other__time" }, time(first![0]!, trip), first![1]!),
                h("span", {}, time(second![0]!, trip), second![1]!),
                h("span", {}, rides(option)),
            ),
            ...warnings(option),
            timeline(option, trip),
        ),
    );
}

/** The options found, or the sentence that says there are none. */
export function journeys(
    found: Journeys,
    direct: Promise<Option | null> | null,
    trip: Trip,
): (Node | null)[] {
    const [best, ...others] = found.options;
    const gaps = found.warnings.includes("adjacent_service_day_not_covered")
        ? h("p", { class: "notice" }, ADJACENT_DAY)
        : null;
    if (!best)
        return [
            h("p", { class: "message" }, NO_OPTION),
            gaps,
            h("p", { class: "basis" }, TIMETABLE),
        ];
    return [
        answer(best, direct, trip),
        ...warnings(best),
        gaps,
        h("p", { class: "basis" }, TIMETABLE),
        timeline(best, trip),
        others.length
            ? h(
                  "section",
                  { class: "others" },
                  h("h2", {}, "ほかの案"),
                  h("ul", {}, ...others.map((option) => another(option, trip))),
              )
            : null,
    ];
}
