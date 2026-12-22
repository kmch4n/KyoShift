type Child = Node | string | null | undefined | false;
type Value = string | number | boolean | EventListener;

/** Build an element. Text always becomes a text node, never markup. */
export function h<K extends keyof HTMLElementTagNameMap>(
    tag: K,
    attributes: Record<string, Value> = {},
    ...children: Child[]
): HTMLElementTagNameMap[K] {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) {
        if (typeof value === "function") element.addEventListener(name, value);
        else if (value === true) element.setAttribute(name, "");
        else if (value !== false) element.setAttribute(name, String(value));
    }
    element.append(
        ...children.filter((c) => c !== null && c !== undefined && c !== false),
    );
    return element;
}

export function byId<T extends HTMLElement>(id: string): T {
    const element = document.getElementById(id);
    if (!element) throw new Error(`missing #${id}`);
    return element as T;
}

/** Text whose dates never break across lines. */
export function withDates(text: string): (Node | string)[] {
    return text
        .split(/(\d{4}年\d{1,2}月\d{1,2}日)/)
        .map((part, index) => (index % 2 ? h("span", { class: "whole" }, part) : part));
}

let count = 0;

export function uniqueId(prefix: string): string {
    count += 1;
    return `${prefix}-${count}`;
}
