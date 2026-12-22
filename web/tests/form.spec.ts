import { expect, test } from "@playwright/test";
import {
    addLuggage,
    at,
    choose,
    fromTo,
    LUGGAGE,
    open,
    search,
    STATION,
    TEMPLE,
} from "./page.ts";

test("mistakes are named at their field and the first one gets the focus", async ({
    page,
}) => {
    await open(page);
    await page.getByRole("combobox", { name: "行き先" }).fill("どこか");
    await expect(page.locator("#destination .help")).toHaveText(
        "一致する停留所や駅がありません",
    );
    await expect(page.locator("#destination [role=status]")).toHaveText(
        "一致する停留所や駅がありません",
    );
    await search(page);
    await expect(page.getByRole("combobox", { name: "出発" })).toBeFocused();
    await expect(page.getByText("停留所か駅を選んでください")).toBeVisible();
    await expect(page.getByText("候補の中から選んでください")).toBeVisible();
    await expect(page.locator("#result")).toBeHidden();

    await fromTo(page, STATION, STATION);
    await search(page);
    await expect(page.getByText("出発と同じ場所です")).toBeVisible();
});

test("two quick taps on the back button stay on the page", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await search(page);
    await expect(page.locator(".plate")).toBeVisible();
    await page.getByRole("button", { name: "条件を変える" }).evaluate((button) => {
        (button as HTMLButtonElement).click();
        (button as HTMLButtonElement).click();
    });
    await expect(page.getByRole("combobox", { name: "出発" })).toHaveValue(
        `${STATION}（地下鉄）`,
    );
    // And it works again after the next search.
    await search(page);
    await expect(page.locator(".plate")).toBeVisible();
    await page.getByRole("button", { name: "条件を変える" }).click();
    await expect(page.locator("#input")).toBeVisible();
});

test("the back button works after a reload and a step forward", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await search(page);
    await expect(page.locator(".plate")).toBeVisible();
    await page.goBack();
    await page.reload();
    await page.goForward();
    await fromTo(page);
    await search(page);
    await expect(page.locator(".plate")).toBeVisible();
    await page.getByRole("button", { name: "条件を変える" }).click();
    await expect(page.locator("#input")).toBeVisible();
    await expect(page.locator("#result")).toBeHidden();
});

test("the skip link keeps the result open", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await search(page);
    await expect(page.locator(".plate")).toBeVisible();
    await page.locator(".skip").focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#result h1")).toBeFocused();
    await expect(page.locator(".plate")).toBeVisible();
    expect(new URL(page.url()).hash).toBe("");
});

test("editing a chosen place drops the choice", async ({ page }) => {
    await open(page);
    await fromTo(page);
    const field = page.getByRole("combobox", { name: "出発" });
    await field.press("End");
    await field.press("Backspace");
    await search(page);
    await expect(page.getByText("候補の中から選んでください")).toBeVisible();
});

test("a slow answer never replaces a newer one", async ({ page }) => {
    await open(page);
    await page.route("**/v1/stops?*", async (route) => {
        const old = route.request().url().includes(encodeURIComponent(LUGGAGE));
        if (old) await new Promise((done) => setTimeout(done, 1_000));
        await route.continue().catch(() => {});
    });
    const field = page.getByRole("combobox", { name: "出発" });
    const slow = page.waitForRequest("**/v1/stops?*");
    await field.fill(LUGGAGE);
    await slow;
    await field.fill(TEMPLE);
    await expect(page.getByRole("option", { name: TEMPLE })).toBeVisible();
    await page.waitForTimeout(1_200);
    await expect(page.getByRole("option")).toHaveCount(1);
    await expect(page.getByRole("option", { name: TEMPLE })).toBeVisible();
});

test("minutes accept full-width digits and refuse the rest", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await addLuggage(page);
    const minutes = page.getByLabel("かかる時間");
    for (const bad of ["", "0", "241", "abc"]) {
        await minutes.fill(bad);
        await search(page);
        await expect(minutes).toHaveAttribute("aria-invalid", "true");
        await expect(minutes).toBeFocused();
    }
    await minutes.fill("３０");
    await search(page);
    await expect(page.locator(".plate__time")).toHaveText("11:20着");
});

test("the nearest toilets come first and the rest on request", async ({ page }) => {
    await open(page);
    await page.getByRole("button", { name: "＋トイレに寄る" }).click();
    await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
    await expect(page.locator(".toilet")).toHaveCount(5);
    await page.getByRole("button", { name: "ほかの2件も表示" }).click();
    await expect(page.locator(".toilet")).toHaveCount(7);
    await expect(page.locator(".toilet input").nth(5)).toBeFocused();

    // The error shows where the traveller is looking, not below the list.
    await choose(page, "出発", STATION);
    await choose(page, "行き先", TEMPLE);
    await search(page);
    await expect(page.getByText("立ち寄るトイレを選んでください")).toBeInViewport();

    // A tap anywhere on a row chooses it and folds the list; arrow keys do not.
    await page.locator(".toilet__more").nth(1).click();
    await expect(page.locator(".toilet")).toHaveCount(1);
    await expect(page.locator(".toilet input")).toBeFocused();
    await expect(page.getByRole("radio", { name: "時間不明トイレ" })).toBeChecked();
    await expect(page.getByText("今使えるかどうかは分かりません")).toBeVisible();
    await page.getByRole("button", { name: "ほかのトイレを選ぶ" }).click();
    await expect(page.locator(".toilet")).toHaveCount(7);
    await page.keyboard.press("ArrowUp");
    await expect(page.getByRole("radio", { name: "試験公衆トイレ" })).toBeChecked();
    await expect(page.locator(".toilet")).toHaveCount(7);
});

test("changing the stop drops the toilet chosen near the old one", async ({ page }) => {
    await open(page);
    await fromTo(page);
    await page.getByRole("button", { name: "＋トイレに寄る" }).click();
    await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
    await page.getByRole("radio", { name: "試験公衆トイレ" }).check();
    await choose(page, "どの停留所か駅の近くで寄るか", "試験北駅");
    await expect(page.locator(".toilet")).toHaveCount(5);
    await search(page);
    await expect(page.getByText("立ち寄るトイレを選んでください")).toBeVisible();
});

test("Enter that confirms a kana conversion does not send the form", async ({
    page,
}) => {
    await open(page);
    const allowed = await page
        .getByRole("combobox", { name: "出発" })
        .evaluate((field) =>
            [{ isComposing: true }, { keyCode: 229 }, {}].map((how) =>
                field.dispatchEvent(
                    new KeyboardEvent("keydown", {
                        key: "Enter",
                        cancelable: true,
                        ...how,
                    }),
                ),
            ),
        );
    expect(allowed).toEqual([false, false, true]);
});

test("stops with the same name stay distinguishable", async ({ page }) => {
    await open(page);
    await page.route("**/v1/stops?*", async (route) => {
        const response = await route.fetch();
        const json = await response.json();
        const [stop] = json.data;
        const twin = { ...stop, id: "twin", platforms: [{ id: "x", label: "Z" }] };
        await route.fulfill({ response, json: { ...json, data: [stop, twin] } });
    });
    await page.getByRole("combobox", { name: "出発" }).fill(LUGGAGE);
    await expect(page.getByRole("option").nth(0)).toContainText("のりば A");
    await page.getByRole("option").nth(1).click();
    await expect(page.locator("#origin .help")).toHaveText("のりば Z");
});

test("a failed toilet list can be asked for again", async ({ page }) => {
    await open(page);
    await page.route("**/v1/facilities?*", (route) => route.abort());
    await page.getByRole("button", { name: "＋トイレに寄る" }).click();
    await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
    await expect(page.getByText("通信できませんでした")).toBeVisible();
    await page.unroute("**/v1/facilities?*");
    await page.getByRole("button", { name: "もう一度調べる" }).click();
    await expect(page.locator(".toilet")).toHaveCount(5);
});

test("leaving a field during a slow search leaves no stale message", async ({
    page,
}) => {
    await open(page);
    const field = page.getByRole("combobox", { name: "出発" });
    await field.fill(STATION);
    await expect(page.getByRole("option")).toHaveCount(1);
    await field.press("Escape");
    await search(page);
    await expect(page.getByText("候補の中から選んでください")).toBeVisible();
    await page.route("**/v1/stops?*", () => {});
    await field.click();
    await expect(page.getByText("候補を調べています")).toBeVisible();
    await field.blur();
    await expect(page.getByText("候補を調べています")).toHaveCount(0);
    await expect(field).not.toHaveAttribute("aria-invalid");
});

test("a slow stop search says that it is working", async ({ page }) => {
    await open(page);
    let answer = (): void => {};
    const held = new Promise<void>((done) => (answer = done));
    await page.route("**/v1/stops?*", async (route) => {
        await held;
        await route.continue();
    });
    await page.getByRole("combobox", { name: "出発" }).fill(STATION);
    await expect(page.getByText("候補を調べています")).toBeVisible();
    answer();
    await expect(page.getByRole("option")).toHaveCount(1);
    await expect(page.getByText("候補を調べています")).toHaveCount(0);
});

test("up to three errands, each of which can be removed", async ({ page }) => {
    await open(page);
    const add = page.getByRole("button", { name: "＋トイレに寄る" });
    for (let n = 0; n < 3; n += 1) await add.click();
    await expect(add).toBeDisabled();
    await expect(page.getByText("寄り道は3か所までです。")).toBeVisible();
    await page.getByRole("button", { name: "トイレに寄るを取り消す" }).first().click();
    await expect(page.locator(".errand")).toHaveCount(2);
    await expect(add).toBeEnabled();
});

for (const how of ["the browser's back button", "the page's own button"]) {
    test(`${how} returns to the input with everything kept`, async ({ page }) => {
        await open(page);
        await fromTo(page);
        await addLuggage(page, "駅前");
        await page.getByLabel("かかる時間").fill("45");
        await at(page, "出発", "2026-12-24T10:00");
        await search(page);
        await expect(page.locator(".plate")).toBeVisible();

        if (how.startsWith("the browser")) await page.goBack();
        else await page.getByRole("button", { name: "条件を変える" }).click();
        await expect(page.locator("#result")).toBeHidden();
        await expect(page.getByRole("combobox", { name: "出発" })).toHaveValue(
            `${STATION}（地下鉄）`,
        );
        await expect(page.getByLabel("預け先の名前")).toHaveValue("駅前");
        await expect(page.getByLabel("かかる時間")).toHaveValue("45");
        await expect(page.locator("#moment")).toHaveValue("2026-12-24T10:00");

        await page.goForward();
        await expect(page.locator(".plate")).toBeVisible();
        await page.reload();
        await expect(page.locator("#input")).toBeVisible();
        await expect(page.getByRole("combobox", { name: "出発" })).toHaveValue("");
    });
}

test("J1 with the keyboard alone", async ({ page }) => {
    await open(page);
    const keys = page.keyboard;
    const pick = async (text: string): Promise<void> => {
        await keys.type(text);
        await expect(page.getByRole("option", { name: text })).toBeVisible();
        await keys.press("ArrowDown");
        await keys.press("Enter");
    };
    await keys.press("Tab");
    await expect(page.getByRole("link", { name: "本文へ移動" })).toBeFocused();
    await page.getByRole("combobox", { name: "出発" }).focus();
    await pick(STATION);
    await keys.press("Tab");
    await keys.press("Enter");
    await expect(
        page.getByRole("combobox", { name: "預け先に近い停留所か駅" }),
    ).toBeFocused();
    await pick(LUGGAGE);
    // Name, minutes, two add buttons, destination.
    for (let n = 0; n < 5; n += 1) await keys.press("Tab");
    await expect(page.getByRole("combobox", { name: "行き先" })).toBeFocused();
    await pick(TEMPLE);
    await keys.press("Tab");
    await expect(page.getByRole("radio", { name: "今すぐ" })).toBeFocused();
    await keys.press("Tab");
    await keys.press("Enter");
    await expect(page.locator(".plate__time")).toHaveText("11:20着");
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
});

test("the list closes with Escape and keeps the text", async ({ page }) => {
    await open(page);
    const field = page.getByRole("combobox", { name: "出発" });
    await field.fill(STATION);
    await expect(page.getByRole("listbox")).toBeVisible();
    await field.press("Escape");
    await expect(page.getByRole("listbox")).toBeHidden();
    await expect(field).toHaveValue(STATION);
    await field.press("ArrowDown");
    await expect(page.getByRole("option")).toBeVisible();
    await field.press("Escape");
    await field.click();
    await expect(page.getByRole("option")).toBeVisible();
    await choose(page, "出発", STATION);
    await expect(field).toHaveValue(`${STATION}（地下鉄）`);

    await page.getByRole("combobox", { name: "行き先" }).focus();
    await field.focus();
    await page.keyboard.type(TEMPLE);
    await expect(field).toHaveValue(TEMPLE);
});
