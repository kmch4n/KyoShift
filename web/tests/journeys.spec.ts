import { expect, test } from "@playwright/test";
import {
    addLuggage,
    at,
    choose,
    fromTo,
    LUGGAGE,
    open,
    refuse,
    search,
    STATION,
    steps,
    TEMPLE,
} from "./page.ts";

const plate = "#result .plate";

test("J1: leave bags, then travel, compared with going directly", async ({ page }) => {
    const sent: string[] = [];
    page.on("request", (request) => {
        if (request.url().endsWith("/v1/journeys")) sent.push(request.postData() ?? "");
    });
    await open(page);
    await fromTo(page);
    await addLuggage(page, "駅前の預かり所");
    await search(page);

    await expect(page.locator(`${plate} .plate__time`)).toHaveText("11:20着");
    await expect(page.locator(".cost__sum")).toHaveText("寄り道で +40分");
    await expect(page.locator(".cost")).toContainText("直接行くと 10:40 着");
    await expect(page.locator(".basis")).toHaveText(
        "時刻表に基づく予定です。遅れや運休は反映していません",
    );
    expect(await steps(page)).toEqual([
        "10:00 試験中央駅 1番のりば 試験線 10:10 試験北駅 2番のりばで降りる",
        "10:10 徒歩 約2分（直線距離からの推定） 荷物前へ",
        "10:12 駅前の預かり所 30分、10:42まで",
        "10:42 待ち 18分",
        "11:00 荷物前 Aのりば 試験206 試験寺 方面 11:20 試験寺で降りる",
        "11:20 試験寺に到着",
    ]);
    // The name of the errand stays on the device, and no place enters the address.
    expect(sent).toHaveLength(2);
    expect(sent.join()).not.toContain("預かり所");
    expect(new URL(page.url()).pathname + new URL(page.url()).search).toBe("/");
});

test("J2: a toilet on the way, with what is published about it", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await page.getByRole("button", { name: "＋トイレに寄る" }).click();
    await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
    const first = page.locator(".toilet").nth(0);
    await expect(first).toContainText("試験公衆トイレ");
    await expect(first).toContainText("利用時間 午前6時から午後9時");
    await expect(first).toContainText("車いす あり、オストメイト なし、ベビー 不明");
    await expect(page.locator(".toilet").nth(1)).toContainText("利用時間 不明");

    await search(page);
    await expect(page.getByText("立ち寄るトイレを選んでください")).toBeVisible();
    await page.getByLabel("試験公衆トイレ").check();
    await search(page);
    expect((await steps(page)).join("\n")).toContain("試験公衆トイレ 10分");
    await expect(page.locator(".cost__sum")).toBeVisible();
});

test("J3: when to leave to be there by a time", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await addLuggage(page);
    await at(page, "到着", "2026-12-23T12:00");
    await search(page);
    await expect(page.locator(`${plate} .plate__time`)).toHaveText("10:20発");
    await expect(page.locator(".plate__facts")).toContainText("11:50 着");
    await expect(page.locator(".cost__sum")).toHaveText("寄り道しても時刻は同じ");
    await expect(page.locator(".cost")).toContainText("直接行くと 10:20 発");
});

test("without an errand nothing is compared", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await search(page);
    await expect(page.locator(`${plate} .plate__time`)).toHaveText("10:40着");
    await expect(page.locator(".cost")).toHaveCount(0);
    await page.locator("summary").first().click();
    await expect(page.locator("details .step--end").first()).toContainText(
        "試験寺に到着",
    );
});

test("a failed comparison leaves the answer without a difference", async ({ page }) => {
    await open(page);
    await page.route("**/v1/journeys", async (route) => {
        const direct = route.request().postDataJSON().visits.length === 0;
        if (direct)
            await route.fulfill({ status: 503, json: { detail: { code: "busy" } } });
        else await route.continue();
    });
    await fromTo(page);
    await addLuggage(page);
    await search(page);
    await expect(page.locator(`${plate} .plate__time`)).toHaveText("11:20着");
    await expect(page.locator(".cost")).toHaveCount(0);
});

test("after the last service the next day is named", async ({ page }) => {
    await open(page, "2026-12-23T23:00:00+09:00");
    await fromTo(page);
    await search(page);
    await expect(page.locator("#result > .notice")).toHaveText(
        "今夜の運行は終了しています。次の始発以降の案です",
    );
    const others = await page.locator("details").count();
    expect(others).toBeGreaterThan(0);
    await expect(page.locator("details .notice")).toHaveCount(others);
    await expect(page.locator(".plate__date")).toHaveText("12月24日（木）");
    expect((await steps(page))[0]).toMatch(/^翌日 10:00/);
});

test("no service is said plainly when the data was searched", async ({ page }) => {
    await open(page);
    await fromTo(page, TEMPLE, STATION);
    await search(page);
    await expect(page.locator(".message")).toHaveText(
        "この条件で乗れる便は見つかりませんでした",
    );
});

test("a date without timetable data shows the covered range", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await at(page, "出発", "2027-05-01T10:00");
    await search(page);
    await expect(page.locator(".message")).toHaveText(
        "この日の時刻表データがありません（対応期間 2026年12月1日から2027年3月31日）",
    );
});

test("a missing neighbouring day is mentioned", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await at(page, "出発", "2027-03-31T10:00");
    await search(page);
    await expect(page.locator(".notice")).toContainText(
        "前後の日の時刻表データがそろっていない",
    );
});

for (const [status, code, text] of [
    [
        503,
        "transit_data_unavailable",
        "時刻表データを利用できません。便がないという意味ではありません",
    ],
    [
        422,
        "search_too_large",
        "条件が複雑なため調べきれませんでした。寄り道を減らすか、時刻を変えてお試しください",
    ],
    [503, "busy", "混み合っています。少し待ってからもう一度お試しください"],
    [429, "rate_limited", "混み合っています。少し待ってからもう一度お試しください"],
    [404, "place_not_found", "選んだ場所が見つかりません。場所を選び直してください"],
    [500, "surprise", "うまく調べられませんでした。時間をおいてもう一度お試しください"],
] as const) {
    test(`${code} is explained, with another try when that can help`, async ({
        page,
    }) => {
        await open(page);
        await refuse(page, status, { code });
        await fromTo(page);
        await search(page);
        await expect(page.locator(".message")).toHaveText(text);
        const again = page.getByRole("button", { name: "もう一度調べる" });
        if (status === 422 || status === 404) return expect(again).toHaveCount(0);
        await page.unroute("**/v1/journeys");
        await again.click();
        await expect(page.locator(plate)).toBeVisible();
    });
}

test("losing the connection is not reported as no service", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await page.route("**/v1/journeys", (route) => route.abort());
    await search(page);
    await expect(page.locator(".message")).toHaveText(
        "通信できませんでした。接続を確認してからもう一度お試しください",
    );
});
