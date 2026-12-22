import AxeBuilder from "@axe-core/playwright";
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
} from "./page.ts";

async function noProblems(page: Page): Promise<void> {
    const { violations } = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
    expect(violations.map((v) => [v.id, v.nodes.map((n) => n.html)])).toEqual([]);
}

async function fits(page: Page): Promise<void> {
    const wide = await page.evaluate(() =>
        [...document.querySelectorAll("body *")]
            .filter((e) => !e.closest(".visually-hidden"))
            .filter((e) => e.getBoundingClientRect().right > innerWidth + 0.5)
            .map((e) => e.outerHTML.slice(0, 80)),
    );
    expect(wide).toEqual([]);
}

for (const scheme of ["light", "dark"] as const) {
    test(`both states are accessible in the ${scheme} theme`, async ({ page }) => {
        test.slow(); // The scan is heavy when other checks run beside it.
        await page.emulateMedia({ colorScheme: scheme });
        await open(page);
        await expect(page.locator(".source")).toHaveCount(3);
        await search(page);
        await noProblems(page);
        await fromTo(page);
        await addLuggage(page);
        await page.getByRole("button", { name: "＋トイレに寄る" }).click();
        await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
        await page.getByLabel("試験公衆トイレ").check();
        await page.getByRole("combobox", { name: "出発" }).fill(STATION);
        await expect(page.getByRole("option")).toBeVisible();
        await noProblems(page);
        await page.getByRole("option").click();
        await search(page);
        await expect(page.locator(".plate")).toBeVisible();
        for (const more of await page.locator("summary").all()) await more.click();
        await noProblems(page);
    });
}

for (const width of [320, 360, 768, 1440]) {
    test(`nothing is cut off at ${width} px`, async ({ page }) => {
        await page.setViewportSize({ width, height: 740 });
        await open(page);
        await fromTo(page);
        await addLuggage(page);
        await at(page, "出発", "2026-12-23T10:00");
        await expect(page.locator(".source")).toHaveCount(3);
        await fits(page);
        const small = await page.evaluate(() =>
            [...document.querySelectorAll("button, .input, .cells label")]
                .filter((e) => e.getBoundingClientRect().height < 44)
                .map((e) => e.outerHTML.slice(0, 80)),
        );
        expect(small).toEqual([]);
        await search(page);
        await expect(page.locator(".plate")).toBeVisible();
        await fits(page);
    });
}

for (const width of [320, 360]) {
    test(`text at twice the size is not cut off at ${width} px`, async ({ page }) => {
        await page.setViewportSize({ width, height: 740 });
        await open(page);
        await page.evaluate(() => (document.documentElement.style.fontSize = "200%"));
        await fromTo(page);
        await addLuggage(page);
        await page.getByRole("button", { name: "＋トイレに寄る" }).click();
        await choose(page, "どの停留所か駅の近くで寄るか", LUGGAGE);
        await fits(page);
        await page.getByRole("radio", { name: "試験公衆トイレ" }).check();
        await search(page);
        await expect(page.locator(".cost__sum")).toBeVisible();
        for (const more of await page.locator("summary").all()) await more.click();
        await fits(page);
    });
}

test("the footer names the sources, their dates and the contact", async ({ page }) => {
    await open(page);
    const foot = page.locator("footer");
    await expect(foot).toContainText(
        "公共交通オープンデータセンターにおいて提供されるものです",
    );
    await expect(foot).toContainText("京都市オープンデータ『公衆トイレ一覧』を利用");
    await expect(foot).toContainText("2026年12月1日から2027年3月31日");
    await expect(foot).toContainText("2026年12月22日");
    await expect(
        foot.getByRole("link", { name: "contact@example.com" }),
    ).toHaveAttribute("href", "mailto:contact@example.com");
});

test("nothing is stored or requested elsewhere, and nothing is blocked", async ({
    page,
    context,
}) => {
    const hosts = new Set<string>();
    const errors: string[] = [];
    page.on("request", (request) => hosts.add(new URL(request.url()).host));
    page.on("console", (message) => {
        if (message.type() === "error") errors.push(message.text());
    });
    page.on("pageerror", (error) => errors.push(error.message));
    await open(page);
    await fromTo(page);
    await search(page);
    await expect(page.locator(".plate")).toBeVisible();
    expect([...hosts]).toEqual([new URL(page.url()).host]);
    expect(errors).toEqual([]);
    expect(await context.cookies()).toEqual([]);
    expect(await page.title()).toBe("移動案 KyoShift");
    expect(await page.evaluate(() => history.state)).toEqual({ view: "result" });
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(
        0,
    );
    expect(await page.evaluate(() => document.fonts.check('16px "Chivo Mono"'))).toBe(
        true,
    );
});
