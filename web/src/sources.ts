import { loadContact, loadSources, type Source } from "./api.ts";
import { h, withDates } from "./dom.ts";
import { dateText, dayOf } from "./time.ts";

function link(text: string, url: string): HTMLElement {
    return h("a", { href: url, rel: "noreferrer" }, text);
}

function row(name: string, value: Node | string): HTMLElement {
    return h(
        "div",
        {},
        h("dt", {}, name),
        h("dd", {}, ...(typeof value === "string" ? withDates(value) : [value])),
    );
}

function entry({ source, feed }: Source): HTMLElement {
    const until = feed?.usable_until;
    return h(
        "section",
        { class: "source" },
        h("h3", {}, link(source.title, source.url)),
        ...(feed ? [] : source.notices.map((text) => h("p", {}, text))),
        h(
            "dl",
            {},
            row("出典", source.attribution),
            source.license_name &&
                source.license_url &&
                row("ライセンス", link(source.license_name, source.license_url)),
            feed?.version && row("データの版", feed.version),
            feed?.valid_from &&
                feed.valid_to &&
                row(
                    "有効期間",
                    `${dateText(feed.valid_from)}から${dateText(feed.valid_to)}`,
                ),
            until && row("利用期限", dateText(until)),
            source.updated_on && row("更新日", dateText(source.updated_on)),
            source.retrieved_at && row("取得日", dateText(dayOf(source.retrieved_at))),
            !feed && row("加工", "必要な項目を抜き出し、表記を変換しています"),
        ),
    );
}

/** The page itself shows only toilets and timetables. */
const USED = new Set(["kyoto-city-toilets", "kyoto-city-bus", "kyoto-city-subway"]);

/** Fill the footer. Both parts appear on their own, whatever happens to the other. */
export function showSources(place: HTMLElement): void {
    const notices = h("div", { class: "notices" });
    const contact = h("p", { class: "contact" });
    place.append(h("h2", {}, "データについて"), notices, contact);

    loadSources()
        .then((all) => {
            const used = all.filter((one) => USED.has(one.source.id));
            const texts = new Set(
                used.flatMap((one) => (one.feed ? one.source.notices : [])),
            );
            notices.append(
                h("ul", {}, ...[...texts].map((text) => h("li", {}, text))),
                h("div", { class: "sources" }, ...used.map(entry)),
            );
        })
        .catch(() => {
            notices.append(h("p", {}, "データの出典を読み込めませんでした。"));
        });
    loadContact()
        .then((address) => {
            if (address)
                contact.append(
                    "お問い合わせ: ",
                    h("a", { href: `mailto:${address}` }, address),
                );
            else contact.append("お問い合わせ先が設定されていません。");
        })
        .catch(() => contact.append("お問い合わせ先を読み込めませんでした。"));
}
