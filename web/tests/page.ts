import { expect, type Page } from "@playwright/test";

export const STATION = "試験中央駅";
export const LUGGAGE = "荷物前";
export const TEMPLE = "試験寺";

export async function open(
    page: Page,
    now = "2026-12-23T10:00:00+09:00",
): Promise<void> {
    await page.clock.setFixedTime(new Date(now));
    await page.goto("/");
}

export async function choose(page: Page, label: string, name: string): Promise<void> {
    await page.getByRole("combobox", { name: label }).fill(name);
    await page.getByRole("option", { name }).click();
}

export async function fromTo(page: Page, from = STATION, to = TEMPLE): Promise<void> {
    await choose(page, "出発", from);
    await choose(page, "行き先", to);
}

export async function addLuggage(page: Page, name = ""): Promise<void> {
    await page.getByRole("button", { name: "＋荷物を預ける" }).click();
    await choose(page, "預け先に近い停留所か駅", LUGGAGE);
    if (name) await page.getByLabel("預け先の名前").fill(name);
}

export async function at(
    page: Page,
    kind: "出発" | "到着",
    time: string,
): Promise<void> {
    await page.locator(".cells").getByText(kind, { exact: true }).click();
    await page.locator("#moment").fill(time);
}

export async function search(page: Page): Promise<void> {
    await page.getByRole("button", { name: "移動案を調べる" }).click();
}

/** The timeline of the first option as lines of text. */
export async function steps(page: Page): Promise<string[]> {
    const lines = page.locator("#result > .timeline > .step");
    await expect(lines.first()).toBeVisible();
    return (await lines.allInnerTexts()).map((text) =>
        text.replace(/\s+/g, " ").trim(),
    );
}

/** Answer the journey search with one of the API's errors. */
export async function refuse(
    page: Page,
    status: number,
    detail: object,
): Promise<void> {
    await page.route("**/v1/journeys", (route) =>
        route.fulfill({ status, json: { detail } }),
    );
}
