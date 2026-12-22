/** Times are shown in Japan time wherever the device is. */

const JAPAN = "+09:00";
const DAY = 86_400_000;

function japanText(moment: Date): string {
    return new Date(moment.getTime() + 9 * 3_600_000).toISOString();
}

/** Now as the value of a datetime-local field, in Japan time. */
export function nowInJapan(): string {
    return japanText(new Date()).slice(0, 16);
}

/** "2026-12-23T10:00" in Japan as an ISO time with its offset. */
export function withOffset(local: string): string {
    return `${local.slice(0, 16)}:00${JAPAN}`;
}

export function isLocalTime(text: string): boolean {
    return (
        /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(text) && !Number.isNaN(Date.parse(text))
    );
}

export function clock(iso: string): string {
    return japanText(new Date(iso)).slice(11, 16).replace(/^0/, "");
}

/** "2026-12-23" as "2026年12月23日". */
export function dateText(day: string): string {
    const [year, month, date] = day.split("-").map(Number);
    return `${year}年${month}月${date}日`;
}

export function dayOf(iso: string): string {
    return japanText(new Date(iso)).slice(0, 10);
}

export function shortDate(iso: string): string {
    const day = dayOf(iso);
    const [, month, date] = day.split("-").map(Number);
    const weekday = "日月火水木金土"[new Date(day).getUTCDay()];
    return `${month}月${date}日（${weekday}）`;
}

/** Say so when a time is not on the day the traveller asked about. */
export function dayMark(iso: string, asked: string): string {
    const days = (Date.parse(dayOf(iso)) - Date.parse(dayOf(asked))) / DAY;
    if (days === 0) return "";
    if (days === 1) return "翌日";
    return days === -1 ? "前日" : shortDate(iso);
}

export function minutesBetween(from: string, to: string): number {
    return Math.round((Date.parse(to) - Date.parse(from)) / 60_000);
}
