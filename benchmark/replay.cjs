// Requires playwright-core 1.55.0 and a local Edge installation.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const {chromium} = require("playwright-core");

const base = process.argv[2] || "http://127.0.0.1:8765/";
const evidence = process.argv[3] || "react-replay.csv";
const seed = 1001;

async function readEvents(page) {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", {name: "Save fixture events"}).click(),
  ]);
  return JSON.parse(await fs.readFile(await download.path(), "utf8"));
}

async function react(browser) {
  const rows = [];
  let startingState;
  let targetPosition;
  let targetId;
  for (let attempt = 1; attempt <= 5; attempt++) {
    const page = await browser.newPage({viewport: {width: 1280, height: 720}});
    try {
      await page.goto(new URL("?fixture=react&seed=" + seed, base).href);
      const area = page.locator("#target-area");
      const bounds = await area.boundingBox();
      assert.ok(bounds, "Target area must be visible");
      await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
      const start = {bounds, text: await page.locator("#reaction-status").textContent(),
        targets: await area.getByRole("button").count(), armed: await page.locator("#arm").isDisabled()};
      assert.deepEqual({text: start.text, targets: start.targets, armed: start.armed},
        {text: "Ready", targets: 0, armed: false});
      startingState ??= start;
      assert.deepEqual(start, startingState);

      // Keyboard activation keeps the pointer at its starting position until the target appears.
      await page.getByRole("button", {name: "Arm target"}).press("Enter");
      const target = page.getByRole("button", {name: "Target", exact: true});
      await target.click();
      const data = await readEvents(page);
      assert.equal(data.seed, seed);
      assert.deepEqual(data.events.map(({event}) => event), ["armed", "target_visible", "target_click"]);
      const [, visible, clicked] = data.events;
      targetId ??= visible.target_id;
      targetPosition ??= [visible.left, visible.top];
      assert.equal(visible.target_id, targetId);
      assert.deepEqual([visible.left, visible.top], targetPosition);
      assert.equal(clicked.target_id, visible.target_id);
      assert.equal(await page.locator("#reaction-status").textContent(), "Clicked " + clicked.target_id);
      const reaction = clicked.time_ms - visible.time_ms;
      assert.ok(reaction >= 0 && reaction < 15000);
      rows.push([attempt, seed, visible.target_id, clicked.target_id, reaction.toFixed(2), "success"]);
    } finally {
      await page.close();
    }
  }
  const header = "attempt,seed,target_id,clicked_id,reaction_ms,outcome";
  await fs.writeFile(evidence, [header, ...rows.map((row) => row.join(",")), ""].join("\n"));
}

async function checkCatalog(browser) {
  const page = await browser.newPage();
  try {
    for (const [fixture, title, id] of [
      ["find", "Harbor Inventory", "CAT-104"],
      ["transfer", "Orchard Maintenance", "CAT-208"],
      ["redirect", "Lantern Checklist", "CAT-309"],
    ]) {
      await page.goto(new URL("?fixture=" + fixture, base).href);
      const query = page.getByRole("searchbox");
      assert.equal(await query.inputValue(), "");
      assert.equal(await page.locator("#selection").textContent(), "No record selected.");
      if (fixture === "redirect") {
        await query.fill("Furnace Inspection");
        await query.press("Enter");
        await page.getByText("Searching…", {exact: true}).waitFor();
      }
      await query.fill(title);
      await query.press("Enter");
      await page.getByRole("button", {name: title + " (" + id + ")"}).click();
      assert.equal(await page.locator("#selection").getAttribute("data-record-id"), id);
      const {events} = await readEvents(page);
      assert.deepEqual(events.filter(({event}) => event === "record_selected").map((row) => row.record_id), [id]);
      assert.deepEqual(events.filter(({event}) => event === "search_results").map((row) => row.record_ids), [[id]]);
    }
  } finally {
    await page.close();
  }
}

async function main() {
  const browser = await chromium.launch({
    channel: "msedge", headless: true, args: ["--disable-background-networking"],
  });
  try {
    await react(browser);
    await checkCatalog(browser);
    console.log("Five React replays passed. Find selection, Transfer source, and Redirect supersession passed.");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
