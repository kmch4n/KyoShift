import { type Facility, type PlaceInput, type StopGroup, toiletsNear } from "./api.ts";
import { h, uniqueId } from "./dom.ts";
import { PlaceField, stopName } from "./place-field.ts";
import { failureText } from "./texts.ts";

export interface Errand {
    place: PlaceInput;
    minutes: number;
    label: string;
    /** Where the traveller walks to; the API leaves it to the caller. */
    placeName: string;
    /** What is published about the place, for the traveller to judge. */
    note?: string;
}

export interface VisitBlock {
    element: HTMLLIElement;
    focus(): void;
    /** Show what is missing and return the first thing to fix, or null. */
    check(): { focus(): void } | null;
    read(): Errand;
}

export const MAX_VISITS = 3;
const MAX_MINUTES = 240;
const SHOWN = 5; // The nearest toilets listed before the rest is asked for.

class Minutes {
    readonly element: HTMLElement;
    private readonly input: HTMLInputElement;
    private readonly help: HTMLParagraphElement;

    constructor(
        label: string,
        value: number,
        private readonly hint: string,
    ) {
        const id = uniqueId("minutes");
        this.help = h("p", { class: "help", id: `${id}-help` }, hint);
        this.input = h("input", {
            class: "input input--short",
            id,
            name: id,
            type: "text",
            inputmode: "numeric",
            autocomplete: "off",
            maxlength: 3,
            value,
            "aria-describedby": this.help.id,
            input: () => this.say(null),
        });
        this.element = h(
            "div",
            { class: "field" },
            h("label", { for: id }, label),
            h("div", { class: "unit" }, this.input, h("span", {}, "分")),
            this.help,
        );
    }

    focus(): void {
        this.input.focus();
    }

    value(): number {
        // Japanese keyboards often leave digits full width.
        const text = this.input.value.normalize("NFKC").trim();
        return /^\d+$/.test(text) ? Number(text) : 0;
    }

    check(): boolean {
        const good = this.value() >= 1 && this.value() <= MAX_MINUTES;
        this.say(good ? null : `1から${MAX_MINUTES}までの数字を入れてください`);
        return good;
    }

    private say(problem: string | null): void {
        this.help.textContent = problem ?? this.hint;
        this.help.classList.toggle("help--error", problem !== null);
        if (problem) this.input.setAttribute("aria-invalid", "true");
        else this.input.removeAttribute("aria-invalid");
    }
}

function block(title: string, remove: () => void, ...parts: Node[]): HTMLLIElement {
    const id = uniqueId("errand");
    const group = h(
        "div",
        { class: "errand", role: "group", "aria-labelledby": id },
        h(
            "div",
            { class: "errand__head" },
            h("h3", { id }, title),
            h(
                "button",
                {
                    class: "btn btn--small",
                    type: "button",
                    "aria-label": `${title}を取り消す`,
                    click: remove,
                },
                "取り消す",
            ),
        ),
        ...parts,
    );
    return h("li", {}, group);
}

export function luggage(remove: () => void): VisitBlock {
    const place = new PlaceField("預け先に近い停留所か駅", "例: 京都駅前");
    const minutes = new Minutes(
        "かかる時間",
        30,
        "停留所を離れてから戻るまで。往復の徒歩と受付を含めます。",
    );
    const id = uniqueId("label");
    const name = h("input", {
        class: "input",
        id,
        name: id,
        type: "text",
        maxlength: 50,
        autocomplete: "off",
    });
    const title = "荷物を預ける";
    return {
        element: block(
            title,
            remove,
            place.element,
            h(
                "div",
                { class: "field" },
                h("label", { for: id }, "預け先の名前（なくても可）"),
                name,
            ),
            minutes.element,
        ),
        focus: () => place.focus(),
        check() {
            const good = [place.check(), minutes.check()];
            return good[0] ? (good[1] ? null : minutes) : place;
        },
        read: () => ({
            place: { stop_group_id: place.stop!.id },
            minutes: minutes.value(),
            label: name.value.trim() || "荷物預かり",
            placeName: stopName(place.stop!),
        }),
    };
}

const EQUIPMENT = {
    wheelchair: "車いす",
    ostomate: "オストメイト",
    baby_support: "ベビー",
};

const PUBLISHED = "掲載時点の情報です。今使えるかどうかは分かりません。";

function hours(item: Facility): string {
    return `利用時間 ${item.opening_hours_text ?? "不明"}`;
}

interface Row {
    item: Facility;
    element: HTMLElement;
}

function known(value: boolean | null): string {
    return value === null ? "不明" : value ? "あり" : "なし";
}

export function toilet(remove: () => void): VisitBlock {
    const group = uniqueId("toilet");
    let chosen: Facility | null = null;
    let loading: AbortController | null = null;
    let rows: Row[] = [];
    let pointed = false;
    const list = h("div", { class: "toilets" });
    const help = h("p", { class: "help", role: "status", id: `${group}-help` });
    const options = h(
        "fieldset",
        { class: "field", "aria-describedby": help.id, hidden: true },
        h("legend", {}, "立ち寄るトイレ"),
        help,
        list,
    );
    options.addEventListener("pointerdown", () => (pointed = true));
    options.addEventListener("keydown", () => (pointed = false));
    const say = (text: string, problem = false): void => {
        help.textContent = text;
        help.classList.toggle("help--error", problem);
    };

    /** The nearest few, every one, or only the choice, so that the form stays short. */
    const show = (wanted: "near" | "all" | "chosen"): void => {
        const shown = rows.filter(({ item }, index) =>
            wanted === "chosen" ? item === chosen : wanted === "all" || index < SHOWN,
        );
        list.replaceChildren(...shown.map(({ element }) => element));
        const hidden = rows.length - shown.length;
        if (!hidden) return;
        const label =
            wanted === "chosen" ? "ほかのトイレを選ぶ" : `ほかの${hidden}件も表示`;
        const open = (): void => {
            show("all");
            const next = wanted === "chosen" ? shown[0] : rows[SHOWN];
            next?.element.querySelector("input")?.focus();
        };
        list.append(h("button", { class: "btn", type: "button", click: open }, label));
    };

    const row = (item: Facility): Row => {
        const id = uniqueId("choice");
        const equipment = Object.entries(EQUIPMENT).map(
            ([key, name]) =>
                `${name} ${known(item.equipment[key as keyof typeof EQUIPMENT])}`,
        );
        const distance = Math.round(item.distance_m ?? 0);
        const element = h(
            "label",
            { class: "toilet" },
            h("input", {
                type: "radio",
                name: group,
                value: item.id,
                "aria-labelledby": `${id}-name`,
                "aria-describedby": `${id}-more`,
                change: () => {
                    chosen = item;
                    say(PUBLISHED);
                    // Arrow keys choose while browsing, so they keep the list open.
                    if (!pointed) return;
                    show("chosen");
                    element.querySelector("input")?.focus();
                },
            }),
            h("span", { class: "toilet__name", id: `${id}-name` }, item.name),
            h(
                "span",
                { class: "toilet__more", id: `${id}-more` },
                h("span", {}, `直線で約${distance}m、${hours(item)}`),
                h("span", {}, equipment.join("、")),
            ),
        );
        return { item, element };
    };

    const load = async (stop: StopGroup | null): Promise<void> => {
        loading?.abort();
        chosen = null;
        rows = [];
        list.replaceChildren();
        options.hidden = stop === null;
        if (!stop) return;
        const current = new AbortController();
        loading = current;
        say("近くのトイレを調べています");
        try {
            const found = await toiletsNear(stop, current.signal);
            if (current.signal.aborted) return;
            rows = found.map(row);
            show("near");
            say(
                found.length
                    ? PUBLISHED
                    : "1km以内に公衆トイレの掲載がありません。別の停留所を選んでください。",
            );
        } catch (error) {
            if (current.signal.aborted) return;
            say(failureText(error), true);
            const again = (): void => {
                place.focus();
                void load(stop);
            };
            list.append(
                h(
                    "button",
                    { class: "btn", type: "button", click: again },
                    "もう一度調べる",
                ),
            );
        }
    };

    const place = new PlaceField(
        "どの停留所か駅の近くで寄るか",
        "近くの公衆トイレを一覧にします。",
        (stop) => void load(stop),
    );
    const minutes = new Minutes(
        "トイレで過ごす時間",
        10,
        "そこまでの徒歩は別に計算します。",
    );
    return {
        element: block("トイレに寄る", remove, place.element, options, minutes.element),
        focus: () => place.focus(),
        check() {
            const good = [place.check(), chosen !== null, minutes.check()];
            if (!good[0]) return place;
            if (!good[1]) {
                const first = list.querySelector("input");
                if (first) say("立ち寄るトイレを選んでください", true);
                return first ?? place;
            }
            return good[2] ? null : minutes;
        },
        read: () => ({
            place: { facility_id: chosen!.id },
            minutes: minutes.value(),
            label: chosen!.name,
            placeName: chosen!.name,
            note: hours(chosen!),
        }),
    };
}
