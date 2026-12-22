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

function known(value: boolean | null): string {
    return value === null ? "不明" : value ? "あり" : "なし";
}

export function toilet(remove: () => void): VisitBlock {
    const group = uniqueId("toilet");
    let chosen: Facility | null = null;
    let loading: AbortController | null = null;
    const list = h("div", { class: "toilets" });
    const help = h("p", { class: "help", role: "status", id: `${group}-help` });
    const options = h(
        "fieldset",
        { class: "field", "aria-describedby": help.id, hidden: true },
        h("legend", {}, "立ち寄るトイレ"),
        list,
        help,
    );
    const say = (text: string, problem = false): void => {
        help.textContent = text;
        help.classList.toggle("help--error", problem);
    };

    const row = (item: Facility): HTMLElement => {
        const id = uniqueId("choice");
        return h(
            "div",
            { class: "toilet" },
            h("input", {
                type: "radio",
                name: group,
                id,
                value: item.id,
                "aria-describedby": `${id}-more`,
                change: () => {
                    chosen = item;
                    say("");
                },
            }),
            h("label", { for: id }, item.name),
            h(
                "div",
                { class: "toilet__more", id: `${id}-more` },
                h(
                    "p",
                    {},
                    `直線で約${Math.round(item.distance_m ?? 0)}m、利用時間 ${item.opening_hours_text ?? "不明"}`,
                ),
                h(
                    "p",
                    {},
                    Object.entries(EQUIPMENT)
                        .map(([key, name]) => {
                            const value = item.equipment[key as keyof typeof EQUIPMENT];
                            return `${name} ${known(value)}`;
                        })
                        .join("、"),
                ),
            ),
        );
    };

    const showMore = (others: Facility[]): HTMLElement => {
        const button = h(
            "button",
            {
                class: "btn",
                type: "button",
                click: () => {
                    const rows = others.map(row);
                    button.replaceWith(...rows);
                    rows[0]?.querySelector("input")?.focus();
                },
            },
            `ほかの${others.length}件も表示`,
        );
        return button;
    };

    const load = async (stop: StopGroup | null): Promise<void> => {
        loading?.abort();
        chosen = null;
        list.replaceChildren();
        options.hidden = stop === null;
        if (!stop) return;
        const current = new AbortController();
        loading = current;
        say("近くのトイレを調べています");
        try {
            const found = await toiletsNear(stop, current.signal);
            if (current.signal.aborted) return;
            list.replaceChildren(...found.slice(0, SHOWN).map(row));
            const others = found.slice(SHOWN);
            if (others.length) list.append(showMore(others));
            say(
                found.length
                    ? "掲載時点の情報です。今使えるかどうかは分かりません。"
                    : "1km以内に公衆トイレの掲載がありません。別の停留所を選んでください。",
            );
        } catch (error) {
            if (!current.signal.aborted) say(failureText(error), true);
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
        }),
    };
}
