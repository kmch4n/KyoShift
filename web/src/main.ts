import { findJourneys, type JourneyRequest, type PlaceInput } from "./api.ts";
import { byId, h, withDates } from "./dom.ts";
import { PlaceField, stopName } from "./place-field.ts";
import { journeys, type Trip } from "./result.ts";
import { showSources } from "./sources.ts";
import { canRetry, failureText } from "./texts.ts";
import { isLocalTime, nowInJapan, withOffset } from "./time.ts";
import { luggage, MAX_VISITS, toilet, type VisitBlock } from "./visits.ts";

const OPTIONS = 3;
const TITLE = document.title;

const form = byId<HTMLFormElement>("form");
const inputView = byId("input");
const resultView = byId("result");
const status = byId("status");
const errandList = byId<HTMLOListElement>("errands");
const moment = byId<HTMLInputElement>("moment");
const momentHelp = byId("moment-help");
const addButtons = [
    byId<HTMLButtonElement>("add-luggage"),
    byId<HTMLButtonElement>("add-toilet"),
];

const origin = new PlaceField("出発", "停留所か駅の名前を入れて、候補から選びます。");
const destination = new PlaceField("行き先", "例: 清水道");
byId("origin").append(origin.element);
byId("destination").append(destination.element);

let blocks: VisitBlock[] = [];
let running: AbortController | null = null;

function add(make: (remove: () => void) => VisitBlock): void {
    if (blocks.length >= MAX_VISITS) return;
    const block = make(() => {
        blocks = blocks.filter((other) => other !== block);
        block.element.remove();
        limit();
        addButtons[0]!.focus();
    });
    blocks.push(block);
    errandList.append(block.element);
    limit();
    block.focus();
}

function limit(): void {
    const full = blocks.length >= MAX_VISITS;
    for (const button of addButtons) button.disabled = full;
    byId("errands-help").textContent = full
        ? "寄り道は3か所までです。"
        : "3か所まで、入れた順に回ります。なくても調べられます。";
}

function when(): string {
    return new FormData(form).get("when") as string;
}

function sayMoment(problem: string | null): void {
    momentHelp.textContent = problem ?? "日本時間で入力します。";
    momentHelp.classList.toggle("help--error", problem !== null);
    if (problem) moment.setAttribute("aria-invalid", "true");
    else moment.removeAttribute("aria-invalid");
}

function changeWhen(): void {
    const kind = when();
    byId("moment-field").hidden = kind === "now";
    byId("moment-label").textContent =
        kind === "arrive" ? "着きたい日時" : "出発する日時";
    if (kind !== "now" && !moment.value) moment.value = nowInJapan();
    sayMoment(null);
}

/** Show every problem at its field and return the first one to fix. */
function check(): { focus(): void } | null {
    const problems: ({ focus(): void } | null)[] = [
        origin.check() ? null : origin,
        ...blocks.map((block) => block.check()),
        destination.check() ? null : destination,
    ];
    if (origin.stop && origin.stop.id === destination.stop?.id && !blocks.length) {
        destination.say("出発と同じ場所です。別の行き先を選んでください");
        problems.push(destination);
    }
    if (when() !== "now") {
        const good = isLocalTime(moment.value);
        sayMoment(good ? null : "日時を入れてください");
        if (!good) problems.push(moment);
    }
    return problems.find((problem) => problem !== null) ?? null;
}

interface Search {
    /** Leave now, whenever the search runs, also when it is repeated. */
    now: boolean;
    trip: Trip;
    wanted: JourneyRequest;
    direct: JourneyRequest | null;
}

function read(): Search {
    const from = origin.stop!;
    const to = destination.stop!;
    const place = (id: string): PlaceInput => ({ stop_group_id: id });
    const errands = blocks.map((block) => block.read());
    const now = when() === "now";
    const asked = withOffset(now ? nowInJapan() : moment.value);
    const arriveBy = when() === "arrive";
    const wanted: JourneyRequest = {
        origin: place(from.id),
        // Labels are only shown here, so they never need to leave the device.
        visits: errands.map((errand) => ({
            place: errand.place,
            minutes: errand.minutes,
        })),
        destination: place(to.id),
        time: arriveBy ? { arrive_by: asked } : { depart_after: asked },
        limit: OPTIONS,
    };
    return {
        now,
        trip: {
            origin: stopName(from),
            destination: stopName(to),
            errands,
            asked,
            arriveBy,
        },
        wanted,
        direct:
            errands.length && from.id !== to.id
                ? { ...wanted, visits: [], limit: 1 }
                : null,
    };
}

/** A search from "now" that is repeated later must not offer departed services. */
function atThisMoment(search: Search): Search {
    if (!search.now) return search;
    const asked = withOffset(nowInJapan());
    const time = { depart_after: asked };
    return {
        ...search,
        trip: { ...search.trip, asked },
        wanted: { ...search.wanted, time },
        direct: search.direct && { ...search.direct, time },
    };
}

function showInput(): void {
    leaving = false;
    running?.abort();
    status.textContent = "";
    document.title = TITLE;
    resultView.hidden = true;
    inputView.hidden = false;
}

let leaving = false;

function back(): void {
    // A second tap would leave the page itself.
    if (leaving) return;
    leaving = true;
    history.back();
}

function frame(trip: Trip, ...content: (Node | null)[]): void {
    resultView.replaceChildren(
        h(
            "div",
            { class: "result__head" },
            h(
                "h1",
                { id: "result-title", tabindex: -1 },
                `${trip.origin}から${trip.destination}`,
            ),
            h("button", { class: "btn", type: "button", click: back }, "条件を変える"),
        ),
        ...content.filter((node) => node !== null),
    );
}

async function run(wanted: Search): Promise<void> {
    const search = atThisMoment(wanted);
    running?.abort();
    const current = new AbortController();
    running = current;
    const { trip } = search;
    status.textContent = "移動案を調べています";
    frame(trip, h("div", { class: "waiting" }, h("p", {}, "移動案を調べています")));
    byId("result-title").focus();
    try {
        // The answer never waits for the comparison, and is worth showing without it.
        const direct =
            search.direct &&
            findJourneys(search.direct, current.signal).then(
                (result) => result.options[0] ?? null,
                () => null,
            );
        const found = await findJourneys(search.wanted, current.signal);
        if (current.signal.aborted) return;
        frame(trip, ...journeys(found, direct, trip));
        status.textContent = found.options.length
            ? `移動案が${found.options.length}件見つかりました`
            : "移動案は見つかりませんでした";
    } catch (error) {
        if (current.signal.aborted) return;
        current.abort();
        const text = failureText(error);
        frame(
            trip,
            h("p", { class: "message message--error" }, ...withDates(text)),
            canRetry(error)
                ? h(
                      "button",
                      { class: "btn", type: "button", click: () => void run(wanted) },
                      "もう一度調べる",
                  )
                : null,
        );
        status.textContent = text;
    }
    byId("result-title").focus();
}

function showResult(search: Search): void {
    leaving = false;
    inputView.hidden = true;
    resultView.hidden = false;
    // The browser keeps titles in its history, so this one names no place.
    document.title = "移動案 KyoShift";
    window.scrollTo(0, 0);
    void run(search);
}

let last: Search | null = null;

form.addEventListener("submit", (event) => {
    event.preventDefault();
    const problem = check();
    if (problem) return problem.focus();
    last = read();
    // The address stays the same: places are never written to the history.
    history.pushState({ view: "result" }, "");
    showResult(last);
});
form.addEventListener("change", (event) => {
    if ((event.target as HTMLInputElement).name === "when") changeWhen();
});
moment.addEventListener("input", () => sayMoment(null));
addButtons[0]!.addEventListener("click", () => add(luggage));
addButtons[1]!.addEventListener("click", () => add(toilet));
window.addEventListener("popstate", (event) => {
    if ((event.state as { view?: string } | null)?.view === "result" && last) {
        return showResult(last);
    }
    // After a reload, going forward finds a result that is no longer known.
    history.replaceState(null, "");
    showInput();
    byId("input-title").focus();
});

// Following the link would add a history entry, which closes the result.
document.querySelector(".skip")!.addEventListener("click", (event) => {
    event.preventDefault();
    byId(resultView.hidden ? "input-title" : "result-title").focus();
});

// A reload keeps the history entry but not the places.
if (history.state) history.replaceState(null, "");
changeWhen();
showSources(byId("sources"));
