import { findStops, type StopGroup } from "./api.ts";
import { h, uniqueId } from "./dom.ts";
import { failureText } from "./texts.ts";

const PAUSE_MS = 250;

export function stopName(stop: StopGroup): string {
    if (stop.mode !== "subway") return stop.name;
    return `${stop.name.replace(/駅$/, "")}駅`;
}

const MODES = { bus: "市バス", subway: "地下鉄", other: "その他" };

function platformText(stop: StopGroup): string {
    const labels = stop.platforms.flatMap((p) => (p.label ? [p.label] : []));
    return labels.length ? `のりば ${labels.sort().join("、")}` : "のりば番号なし";
}

/** A text field that only accepts a stop or station chosen from the search. */
export class PlaceField {
    readonly element: HTMLElement;
    stop: StopGroup | null = null;
    private readonly input: HTMLInputElement;
    private readonly list: HTMLUListElement;
    private readonly help: HTMLParagraphElement;
    private readonly live: HTMLParagraphElement;
    private readonly hint: string;
    private found: StopGroup[] = [];
    private active = -1;
    private timer = 0;
    private searching: AbortController | null = null;

    constructor(
        label: string,
        hint: string,
        private readonly onChoose: (stop: StopGroup | null) => void = () => {},
    ) {
        this.hint = hint;
        const id = uniqueId("place");
        this.help = h("p", { class: "help", id: `${id}-help` }, hint);
        this.live = h("p", { class: "visually-hidden", role: "status" });
        this.list = h("ul", {
            class: "found",
            role: "listbox",
            id: `${id}-list`,
            "aria-label": `${label}の候補`,
            hidden: true,
        });
        this.input = h("input", {
            class: "input",
            id,
            type: "text",
            name: id,
            role: "combobox",
            autocomplete: "off",
            spellcheck: "false",
            enterkeyhint: "search",
            maxlength: 100,
            "aria-autocomplete": "list",
            "aria-expanded": "false",
            "aria-controls": this.list.id,
            "aria-describedby": this.help.id,
            input: () => this.typed(),
            // Typing over a chosen place replaces it.
            focus: () => this.stop && this.input.select(),
            blur: () => this.close(),
            keydown: (event) => this.key(event as KeyboardEvent),
        });
        this.element = h(
            "div",
            { class: "field place" },
            h("label", { for: id }, label),
            h("div", { class: "place__box" }, this.input, this.list),
            this.help,
            this.live,
        );
    }

    focus(): void {
        this.input.focus();
    }

    /** Name what is wrong at the field; true when a stop is chosen. */
    check(): boolean {
        const problem = this.stop
            ? null
            : this.input.value.trim()
              ? "候補の中から選んでください"
              : "停留所か駅を選んでください";
        this.say(problem);
        return problem === null;
    }

    say(problem: string | null): void {
        // An example is no longer useful beside the chosen place.
        this.help.textContent = problem ?? (this.stop ? "" : this.hint);
        this.help.classList.toggle("help--error", problem !== null);
        if (problem) this.input.setAttribute("aria-invalid", "true");
        else this.input.removeAttribute("aria-invalid");
    }

    private typed(): void {
        const had = this.stop !== null;
        this.stop = null;
        if (had) this.onChoose(null);
        this.say(null);
        this.cancel();
        const text = this.input.value.trim();
        if (!text) return this.close();
        this.timer = window.setTimeout(() => void this.search(text), PAUSE_MS);
    }

    private cancel(): void {
        window.clearTimeout(this.timer);
        if (this.searching && !this.input.hasAttribute("aria-invalid")) this.say(null);
        this.searching?.abort();
        this.searching = null;
    }

    private async search(text: string): Promise<void> {
        const searching = new AbortController();
        this.searching = searching;
        const slow = window.setTimeout(() => {
            if (!searching.signal.aborted) this.help.textContent = "候補を調べています";
        }, PAUSE_MS);
        try {
            const found = await findStops(text, searching.signal);
            if (searching.signal.aborted) return;
            this.say(null);
            this.show(found);
            if (!found.length) this.say("一致する停留所や駅がありません");
        } catch (error) {
            if (searching.signal.aborted) return;
            this.close();
            this.say(failureText(error));
        } finally {
            window.clearTimeout(slow);
        }
    }

    private show(found: StopGroup[]): void {
        this.found = found;
        this.active = -1;
        this.input.removeAttribute("aria-activedescendant");
        const key = (stop: StopGroup): string => `${stop.mode}:${stop.name}`;
        const repeated = (stop: StopGroup): boolean =>
            found.filter((other) => key(other) === key(stop)).length > 1;
        this.list.replaceChildren(
            ...found.map((stop, index) =>
                h(
                    "li",
                    {
                        role: "option",
                        id: `${this.list.id}-${index}`,
                        "aria-selected": "false",
                        // Keep the focus, so that blur does not close the list first.
                        pointerdown: (event) => event.preventDefault(),
                        click: () => this.choose(stop),
                    },
                    h("span", { class: "found__name" }, stopName(stop)),
                    h("span", { class: "found__mode" }, MODES[stop.mode]),
                    repeated(stop) &&
                        h("span", { class: "found__more" }, platformText(stop)),
                ),
            ),
        );
        const open = found.length > 0 && document.activeElement === this.input;
        this.list.hidden = !open;
        this.input.setAttribute("aria-expanded", String(open));
        this.live.textContent = found.length ? `候補が${found.length}件あります` : "";
    }

    private close(): void {
        this.cancel();
        this.list.hidden = true;
        this.active = -1;
        this.input.setAttribute("aria-expanded", "false");
        this.input.removeAttribute("aria-activedescendant");
        this.live.textContent = "";
    }

    private choose(stop: StopGroup): void {
        this.stop = stop;
        this.input.value = `${stopName(stop)}（${MODES[stop.mode]}）`;
        this.say(null);
        this.close();
        this.onChoose(stop);
    }

    private key(event: KeyboardEvent): void {
        if (event.isComposing || this.list.hidden) {
            // Enter that confirms a kana conversion must not send the form.
            if (event.isComposing && event.key === "Enter") event.preventDefault();
            return;
        }
        const last = this.found.length - 1;
        if (event.key === "ArrowDown")
            this.mark(this.active < last ? this.active + 1 : 0);
        else if (event.key === "ArrowUp")
            this.mark(this.active > 0 ? this.active - 1 : last);
        else if (event.key === "Escape") this.close();
        else if (event.key === "Enter") {
            const stop = this.found[this.active];
            if (stop) this.choose(stop);
            else this.mark(0);
        } else return;
        event.preventDefault();
    }

    private mark(index: number): void {
        this.active = index;
        [...this.list.children].forEach((item, position) => {
            item.setAttribute("aria-selected", String(position === index));
            if (position === index) item.scrollIntoView({ block: "nearest" });
        });
        this.input.setAttribute("aria-activedescendant", `${this.list.id}-${index}`);
    }
}
