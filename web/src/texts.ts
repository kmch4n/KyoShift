import { Failure } from "./api.ts";
import { dateText } from "./time.ts";

/** Wording fixed by docs/specs/web-ui.md. */
export const TIMETABLE = "時刻表に基づく予定です。遅れや運休は反映していません";
export const NEXT_SERVICE_DAY = "今夜の運行は終了しています。次の始発以降の案です";
export const NO_OPTION = "この条件で乗れる便は見つかりませんでした";
export const ADJACENT_DAY =
    "前後の日の時刻表データがそろっていないため、ここにない便があるかもしれません";

export function walkText(minutes: number): string {
    return `徒歩 約${minutes}分（直線距離からの推定）`;
}

const FAILURES: Record<string, string> = {
    transit_data_unavailable:
        "時刻表データを利用できません。便がないという意味ではありません",
    search_too_large:
        "条件が複雑なため調べきれませんでした。寄り道を減らすか、時刻を変えてお試しください",
    busy: "混み合っています。少し待ってからもう一度お試しください",
    rate_limited: "混み合っています。少し待ってからもう一度お試しください",
    place_not_found: "選んだ場所が見つかりません。場所を選び直してください",
    offline: "通信できませんでした。接続を確認してからもう一度お試しください",
    failed: "うまく調べられませんでした。時間をおいてもう一度お試しください",
};

/** Asking again with the same conditions gives the same answer to these. */
const FINAL = new Set([
    "service_date_not_covered",
    "search_too_large",
    "place_not_found",
]);

export function canRetry(error: unknown): boolean {
    return !(error instanceof Failure && FINAL.has(error.code));
}

export function failureText(error: unknown): string {
    if (error instanceof Failure && error.code === "service_date_not_covered") {
        const { valid_from: from, valid_to: to } = error.detail;
        const range =
            from && to ? `（対応期間 ${dateText(from)}から${dateText(to)}）` : "";
        return `この日の時刻表データがありません${range}`;
    }
    const code = error instanceof Failure ? error.code : "failed";
    return FAILURES[code] ?? FAILURES["failed"]!;
}
