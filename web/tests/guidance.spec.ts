import { expect, type Page, test } from "@playwright/test";
import {
    addLuggage,
    at,
    choose,
    fromTo,
    LUGGAGE,
    open,
    search,
    STATION,
    steps,
    TEMPLE,
} from "./page.ts";

const time = ".plate__time";

function isDirect(page: { postDataJSON(): { visits: unknown[] } }): boolean {
    return page.postDataJSON().visits.length === 0;
}

/** Move the direct trip, to reach costs that the synthetic timetable has not. */
async function shiftDirect(page: Page, minutes: number): Promise<void> {
    const shift = (iso: string): string =>
        new Date(Date.parse(iso) + minutes * 60_000).toISOString();
    await page.route("**/v1/journeys", async (route) => {
        if (!isDirect(route.request())) return route.continue();
        const response = await route.fetch();
        const json = await response.json();
        const [first] = json.options;
        first.departure = shift(first.departure);
        first.arrival = shift(first.arrival);
        await route.fulfill({ response, json });
    });
}

test("an errand can mean leaving earlier to arrive by the same time", async ({
    page,
}) => {
    await open(page);
    await fromTo(page);
    await addLuggage(page);
    await page.getByLabel("かかる時間").fill("60");
    await at(page, "到着", "2026-12-23T12:00");
    await search(page);
    await expect(page.locator(time)).toHaveText("10:00発");
    await expect(page.locator(".cost__sum")).toHaveText("寄り道で 20分早く出発");
    await expect(page.locator(".cost")).toContainText("直接行くと 10:20 発");
});

test("an errand that saves time is not shown as a cost", async ({ page }) => {
    await open(page);
    await shiftDirect(page, 60);
    await fromTo(page);
    await addLuggage(page);
    await search(page);
    await expect(page.locator(".cost__sum")).toHaveText("直接行くより20分早く着く");
    await page.goBack();
    await page.unroute("**/v1/journeys");
    await shiftDirect(page, -30);
    await at(page, "到着", "2026-12-23T12:00");
    await search(page);
    await expect(page.locator(".cost__sum")).toHaveText("直接行くより30分遅く出られる");
});

test("arriving just after midnight can mean leaving the day before", async ({
    page,
}) => {
    await open(page);
    await fromTo(page);
    await at(page, "到着", "2026-12-24T00:20");
    await search(page);
    await expect(page.locator(".plate__date")).toHaveText("12月23日（水）");
    expect((await steps(page))[0]).toMatch(/^前日 10:20/);
});

test("each errand keeps its own name, and walks lead to the right place", async ({
    page,
}) => {
    await open(page);
    await fromTo(page, STATION, LUGGAGE);
    await addLuggage(page, "一つ目");
    await page.getByRole("button", { name: "＋トイレに寄る" }).click();
    await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
    await page.getByRole("radio", { name: "試験公衆トイレ" }).check();
    await search(page);
    const lines = await steps(page);
    const at = (text: string): number => lines.findIndex((line) => line.includes(text));
    expect(at("一つ目 30分")).toBeGreaterThan(0);
    expect(at("試験公衆トイレへ")).toBeGreaterThan(at("一つ目 30分"));
    const toilet = at("試験公衆トイレ 10分");
    expect(toilet).toBeGreaterThan(at("試験公衆トイレへ"));
    expect(lines[toilet]).toContain("利用時間 午前6時から午後9時");
    expect(lines[toilet + 1]).toMatch(/徒歩 .*荷物前へ$/);
});

test("a round trip has nothing to compare with", async ({ page }) => {
    let sent = 0;
    page.on("request", (request) => (sent += +request.url().endsWith("/v1/journeys")));
    await open(page);
    await fromTo(page, LUGGAGE, LUGGAGE);
    await addLuggage(page);
    await search(page);
    await expect(page.locator(time)).toBeVisible();
    await expect(page.locator(".cost")).toHaveCount(0);
    expect(sent).toBe(1);
});

test("the answer does not wait for the comparison", async ({ page }) => {
    await open(page);
    let answer = (): void => {};
    const held = new Promise<void>((done) => (answer = done));
    await page.route("**/v1/journeys", async (route) => {
        if (isDirect(route.request())) await held;
        await route.continue();
    });
    await fromTo(page);
    await addLuggage(page);
    await search(page);
    await expect(page.locator(time)).toHaveText("11:20着");
    await expect(page.locator(".cost")).toHaveText("直接行く場合と比べています");
    await expect(page.locator(".cost")).toHaveRole("status");
    answer();
    await expect(page.locator(".cost__sum")).toHaveText("寄り道で +40分");
});

test("leaving now means the moment of each search", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await page.route("**/v1/journeys", (route) => route.abort());
    await search(page);
    await expect(page.locator(".message")).toBeVisible();
    await page.unroute("**/v1/journeys");
    await page.clock.setFixedTime(new Date("2026-12-23T10:15:00+09:00"));
    await page.getByRole("button", { name: "もう一度調べる" }).click();
    await expect(page.locator(".plate__facts")).toContainText("10:20 発");

    await page.goBack();
    await page.clock.setFixedTime(new Date("2026-12-23T23:00:00+09:00"));
    await page.goForward();
    await expect(page.locator(".plate__date")).toHaveText("12月24日（木）");
});

test("a repeated search compares and marks days from its own moment", async ({
    page,
}) => {
    await open(page);
    await fromTo(page);
    await addLuggage(page);
    await search(page);
    await expect(page.locator(".cost__sum")).toHaveText("寄り道で +40分");
    const arrival = await page.locator(time).textContent();
    await page.goBack();

    await page.clock.setFixedTime(new Date("2026-12-23T10:15:00+09:00"));
    const sent: unknown[] = [];
    page.on("request", (request) => {
        if (request.url().endsWith("/v1/journeys")) {
            sent.push(request.postDataJSON().time.depart_after);
        }
    });
    await page.goForward();
    await expect(page.locator(".cost__sum")).toBeVisible();
    expect(sent).toEqual(Array(2).fill("2026-12-23T10:15:00+09:00"));
    expect(arrival).toBe("11:20着");

    // From the next morning, that day is no longer "the next day".
    await page.goBack();
    await page.clock.setFixedTime(new Date("2026-12-24T09:00:00+09:00"));
    await page.goForward();
    await expect(page.locator(".plate__date")).toHaveText("12月24日（木）");
    await expect(page.locator(".cost__sum")).toBeVisible();
    await expect(page.locator("#result")).not.toContainText("翌日");
});

test("an abandoned search is cancelled and never shows its answer", async ({
    page,
}) => {
    await open(page);
    let first = true;
    let answer = (): void => {};
    const held = new Promise<void>((done) => (answer = done));
    await page.route("**/v1/journeys", async (route) => {
        const old = first;
        first = false;
        if (old) await held;
        await route.continue().catch(() => {});
    });
    await fromTo(page);
    const cancelled = page.waitForEvent("requestfailed");
    await search(page);
    await expect(page.locator(".waiting")).toBeVisible();
    await page.goBack();
    await cancelled;
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();

    await at(page, "出発", "2026-12-23T11:00");
    await choose(page, "出発", LUGGAGE);
    await search(page);
    await expect(page.locator(time)).toHaveText("11:20着");
    answer();
    await page.waitForTimeout(300);
    await expect(page.locator("#result h1")).toHaveText(`${LUGGAGE}から${TEMPLE}`);
});

test("a search that never answers is not reported as a lost connection", async ({
    page,
}) => {
    await page.clock.install({ time: new Date("2026-12-23T10:00:00+09:00") });
    await page.goto("/");
    const pick = async (label: string, name: string): Promise<void> => {
        await page.getByRole("combobox", { name: label }).fill(name);
        await page.clock.runFor(300);
        await page.getByRole("option", { name }).click();
    };
    await pick("出発", STATION);
    await pick("行き先", TEMPLE);
    await page.route("**/v1/journeys", () => {});
    await search(page);
    await expect(page.locator(".waiting")).toBeVisible();
    await page.clock.runFor(31_000);
    await expect(page.locator(".message")).toHaveText(
        "うまく調べられませんでした。時間をおいてもう一度お試しください",
    );
});
