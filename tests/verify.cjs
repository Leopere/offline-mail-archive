const assert = require("node:assert/strict");
const [engine, url, mode] = process.argv.slice(2);
async function test() {
  const browser = await require("playwright")[engine].launch();
  try {
    const p = await browser.newPage();
    p.setDefaultTimeout(6000);
    const errors = [],
      network = [],
      files = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("console", (e) => {
      if (e.type() === "error") errors.push(e.text());
    });
    p.on("request", (r) => {
      if (!r.url().startsWith("file:")) network.push(r.url());
      else files.push(r.url());
    });
    await p.goto(url);
    await p.waitForSelector(".row");
    const titles = () => p.locator(".row strong").allTextContents();
    async function search(text) {
      await p.fill("#q", text);
      await p.waitForTimeout(240);
    }
    assert.deepEqual(await p.locator("aside button").allTextContents(), [
      "All mail",
      "Inbox",
      "Projects",
    ]);
    await p.click("text=Projects");
    assert.deepEqual(await titles(), ["Notes"]);
    await p.click("text=All mail");
    await search("receipt");
    assert.equal(await p.inputValue("#sort"), "Best match");
    assert.deepEqual((await titles()).slice(0, 2), ["Receipt", "Notes"]);
    await p.selectOption("#sort", "Newest");
    assert.equal((await titles())[0], "Notes");
    await search('"blue moon"');
    assert.deepEqual(await titles(), ["Receipt"]);
    await search("");
    await p.fill("#start", "2020-01-02");
    await p.fill("#end", "2020-01-02");
    assert.deepEqual(await titles(), ["Receipt"]);
    await p.fill("#start", "");
    await p.fill("#end", "");
    await p.check("#has");
    assert.deepEqual(await titles(), ["Receipt"]);
    await p.click(".row");
    await p.waitForSelector("pre");
    assert.equal((await p.textContent("pre")).trim(), "blue moon");
    assert.match(
      await p.getAttribute("article a", "href"),
      /^archive_data\/attachments\/1\/1-.*txt$/,
    );
    await p.click("article button");
    await p.uncheck("#has");
    await search("automobile");
    const score = await p.evaluate(() => rank("automobile")[0][0].score);
    assert.ok(Math.abs(score - (+mode ? 2 : 1) / 61) < 1e-9);
    await search("car");
    if (+mode) {
      assert.equal(await p.textContent("h3"), "Similar emails");
      assert.ok((await titles()).includes("automobile"));
      await p.click("text=Projects");
      assert.ok(!(await titles()).includes("automobile"));
    } else {
      assert.deepEqual(await titles(), []);
      assert.ok(!files.some((s) => s.includes("semantic_")));
    }
    assert.deepEqual(network, []);
    assert.deepEqual(errors, []);
    console.log(engine, mode, "zero external requests and errors");
  } finally {
    await browser.close();
  }
}
test().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
