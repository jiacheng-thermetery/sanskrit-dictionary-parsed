// Drives the interface in a phone-sized browser and checks it against the analyser.
//
//   python tools/ui_dev_server.py --port 8765 &
//   node android/scripts/ui_check.mjs [http://127.0.0.1:8765] [--out DIR]
//
// Needs the npm package playwright (a global install will do). Screenshots go to DIR
// (default: a directory "sktwords-ui" in the system's temporary directory). Exit status 0
// only when every assertion holds.
import { createRequire } from "node:module";
import { execSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
let chromium;
try {
  ({ chromium } = require("playwright"));
} catch (e) {
  ({ chromium } = require(join(execSync("npm root -g").toString().trim(), "playwright")));
}

const args = process.argv.slice(2);
const at = args.indexOf("--out");
const OUT = at >= 0 ? args.splice(at, 2)[1] : join(tmpdir(), "sktwords-ui");
const BASE = (args[0] || "http://127.0.0.1:8765").replace(/\/+$/, "").replace(/\/ui$/, "");
mkdirSync(OUT, { recursive: true });

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const fixture = readFileSync(join(root, "tests", "fixtures", "bg_1_1-20.tsv"), "utf8")
  .split("\n").filter((l) => l && !l.startsWith("#")).map((l) => l.split("\t"));
const verse = ["1.2a", "1.2b", "1.3a", "1.3b"].map((id) => {
  const row = fixture.find((r) => r[0] === id);
  if (!row) throw new Error("no line " + id + " in the fixture");
  return row[1];
}).join("\n");

const INPUTS = [
  ["gita", "dharmakṣetre kurukṣetre samavetā yuyutsavaḥ"],
  ["heart", "āryāvalokiteśvaro bodhisattvo gambhīrāṃ prajñāpāramitācaryāṃ caramāṇo vyavalokayati sma"],
  ["verse", verse],
  ["deva", "धर्मक्षेत्रे कुरुक्षेत्रे समवेता युयुत्सवः"],
  ["hk", "dharmakSetre kurukSetre"],
  ["word", "gacchati"],
  ["rama", "rāmaḥ"],
  ["perfect", "babhūvuḥ"],
  ["wrapped", "paryasyatpṛthumaṇimekhalāṃśujālaṃ saṃjajñe yutakam ivāntarīyam ūrvoḥ"],
  ["mixed", "The word dharma means law and karma is action"],
  ["foreign", "hello computer"],
  ["empty", ""],
  ["markup", "<img src=x onerror=alert(1)> rāmaḥ"],
];
const VIEWS = [
  { name: "412", width: 412, height: 915 },
  { name: "360", width: 360, height: 740 },
  { name: "412-large", width: 412, height: 915, font: 130 },
  { name: "360-large", width: 360, height: 740, font: 130 },
  { name: "412-dark", width: 412, height: 915, dark: true },
  { name: "360-huge", width: 360, height: 740, font: 200 },
  { name: "360-large-deva", width: 360, height: 740, font: 130, script: "devanagari" },
];

let checks = 0;
let failures = 0;
function check(ok, what, detail) {
  checks++;
  if (!ok) { failures++; console.log("FAIL  " + what + (detail ? ": " + detail : "")); }
}
const same = (a, b, what) => check(a === b, what, JSON.stringify(a) + " is not " + JSON.stringify(b));

async function api(text, script) {
  const r = await fetch(BASE + "/api/analyze", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, options: { scheme: "auto", script, k: 3 } }),
  });
  return r.json();
}

// What must hold on every screen: no sideways scrolling, buttons large enough, readable colours.
async function sound(page, where) {
  const m = await page.evaluate(() => {
    const visible = (e) => e.getClientRects().length > 0;
    const small = [...document.querySelectorAll("button")].filter(visible).map((b) => {
      const r = b.getBoundingClientRect();
      return [b.textContent.trim() || b.getAttribute("aria-label"), Math.min(r.width, r.height)];
    }).filter((x) => x[1] < 43.99);
    const rgb = (s) => (s.match(/[\d.]+/g) || []).map(Number);
    const lum = (c) => {
      const v = c.slice(0, 3).map((x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
      return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
    };
    const ground = (e) => {
      for (; e; e = e.parentElement) {
        const c = rgb(getComputedStyle(e).backgroundColor);
        if (c.length === 3 || c[3] === 1) return c;
      }
      return [255, 255, 255];
    };
    const faint = new Set();
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const e = walk.currentNode.parentElement;
      const t = walk.currentNode.textContent.trim();
      if (!t || t === "|" || !visible(e) || e.closest(".found, script, noscript")) continue;
      const a = lum(rgb(getComputedStyle(e).color)), b = lum(ground(e));
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (ratio < 4.5) faint.add(t.slice(0, 30) + " " + ratio.toFixed(2));
    }
    // text that sticks out of the screen without making the page scroll
    const out = [...document.querySelectorAll("#main *, .panel *")]
      .filter((e) => visible(e) && !e.closest(".keys, .track, svg"))
      .filter((e) => { const r = e.getBoundingClientRect(); return r.right > innerWidth + 0.5 || r.left < -0.5; })
      .map((e) => e.className || e.tagName);
    return { scroll: document.documentElement.scrollWidth, inner: window.innerWidth, small, faint: [...faint], out };
  });
  check(m.scroll <= page.viewportSize().width, where + " page width", m.scroll + " px");
  check(!m.small.length, where + " buttons under 44 px", JSON.stringify(m.small));
  check(!m.faint.length, where + " contrast under 4.5", m.faint.join("; "));
  check(!m.out.length, where + " runs off the screen", m.out.join(", "));
}

// What must hold for every result: whole glosses, no gap where a meaning belongs, the bars of
// the divided line beside their words.
async function legible(page, where) {
  const m = await page.evaluate(() => {
    const visible = (e) => e.getClientRects().length > 0;
    const texts = [...document.querySelectorAll(".meaning, .what, .gloss, .other-plain, .role")].filter(visible)
      .map((e) => e.textContent);
    const count = (t, c) => t.split(c).length;
    const heads = [...document.querySelectorAll(".word, .member")].filter(visible)
      .filter((e) => !e.querySelector(":scope > .nest, :scope > .unread-note"));
    const bars = [...document.querySelectorAll(".divided .rule")].filter((b) => {
      const r = document.createRange();
      r.selectNodeContents(b.previousSibling);
      const word = [...r.getClientRects()].pop(), bar = b.getBoundingClientRect();
      return bar.left - word.right > 12 || Math.abs(bar.bottom - word.bottom) > 6;
    });
    // labels and the parts of words that take more than one row
    const torn = [...document.querySelectorAll(".actions button, .divided button")]
      .flatMap((b) => [...b.childNodes]).filter((n) => n.nodeType === 3).filter((n) => {
        const r = document.createRange();
        r.selectNodeContents(n);
        return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1;
      });
    return {
      torn: torn.map((n) => n.textContent),
      open: texts.filter((t) => count(t, "(") !== count(t, ")")),
      gaps: heads.filter((e) => !e.querySelector(":scope > .meaning, :scope > .no-meaning")).map((e) => e.textContent.slice(0, 40)),
      twice: texts.filter((t) => /(reduplication|prefix|stem|root), \1/.test(t)),
      bars: bars.map((b) => b.parentNode.textContent),
      bad: document.getElementById("lines").textContent.match(/undefined|\bNone\b|\bnull\b|NaN|\[object/g) || [],
    };
  });
  check(!m.open.length, where + " a gloss is cut inside brackets", m.open.join(" / "));
  check(!m.torn.length, where + " a label or a word is broken inside", m.torn.join(" / "));
  check(!m.gaps.length, where + " a word says nothing about its meaning", m.gaps.join(" / "));
  check(!m.twice.length, where + " a role is named twice", m.twice.join(" / "));
  check(!m.bars.length, where + " a bar is away from its word", m.bars.join(" / "));
  check(!m.bad.length, where + " internals shown", m.bad.join(", "));
}

const browser = await chromium.launch();
for (const v of VIEWS) {
  const context = await browser.newContext({
    viewport: { width: v.width, height: v.height }, deviceScaleFactor: 2,
    colorScheme: v.dark ? "dark" : "light", hasTouch: true, isMobile: true,
    reducedMotion: "reduce",
  });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("dialog", (d) => { errors.push("dialog: " + d.message()); d.dismiss(); });
  page.on("request", (r) => { if (!r.url().startsWith(BASE + "/")) errors.push("request to " + r.url()); });
  await page.goto(BASE + "/ui/");
  if (v.font) {
    await page.evaluate((f) => {
      document.documentElement.style.fontSize = f + "%";
      window.dispatchEvent(new Event("resize"));
    }, v.font);
  }
  if (v.dark) same(await page.getAttribute("html", "data-theme"), "dark", v.name + " theme");
  const script = v.script || "iast";
  if (v.script) {
    await page.click("#open-settings");
    await page.click(`#setting-script [data-script=${script}]`);
    await page.click("#settings .back");
  }
  await sound(page, v.name + " start");
  await page.screenshot({ path: join(OUT, `${v.name}-start.png`) });

  for (const [name, text] of INPUTS) {
    const where = v.name + " " + name;
    await page.fill("#text", text);
    await page.click("#analyse");
    const want = await api(text, script);
    if (name === "empty") {
      same(want.state, "empty", where + " state");
      check(await page.isVisible("#status"), where + " says what to do");
      check(await page.isHidden("#results"), where + " shows no result");
    } else {
      await page.waitForFunction((n) => {
        const r = document.getElementById("results");
        const typed = [...document.querySelectorAll(".typed")].map((e) => e.textContent).join("\n");
        return !r.hidden && !r.classList.contains("stale") && typed === n;
      }, want.lines.map((l) => l.input).join("\n"), { timeout: 60000 });
      if (want.lines.length > 1) {
        // a passage: the division of every line, and the words of a line only when asked for
        same(await page.$$eval(".word", (x) => x.length), 0, where + " words are folded");
        const high = await page.evaluate(() => document.documentElement.scrollHeight / innerHeight);
        check(v.font || high < 2.5, where + " a passage of four lines in little space", high.toFixed(1) + " screens");
        await sound(page, where + " folded");
        await page.screenshot({ path: join(OUT, `${v.name}-${name}.png`), fullPage: true });
        await page.click(".line:nth-child(2) .divided button >> nth=-1");
        same(await page.$$eval(".word", (x) => x.length), want.lines[1].segmentations[0].words.length,
          where + " tapping a word opens its line and no other");
        const y = await page.$eval(".line:nth-child(2) .word >> nth=-1", (e) => e.getBoundingClientRect().top);
        const end = await page.evaluate(() => scrollY + innerHeight > document.documentElement.scrollHeight - 2);
        check(y >= -1 && y < v.height * (end ? 1 : 0.5), where + " and leads to the word", String(y));
        await page.screenshot({ path: join(OUT, `${v.name}-${name}-tapped.png`) });
        await page.$$eval(".line > .fold[aria-expanded=false]", (bs) => bs.forEach((b) => b.click()));
      }
      const guessed = want.lines.some((l) => l.guessed);
      same(await page.isVisible("#read-note"), guessed, where + " tells how the text was read");
      if (name === "mixed") {
        same(await page.textContent("#read-note"), "Read as SLP1 (rAmaH). Change", where + " names the script");
      }
      const got = await page.$$eval(".line", (ls) => ls.map((l) => ({
        divided: l.querySelector(".divided").textContent,
        blocks: l.querySelectorAll(".word").length,
        heads: [...l.querySelectorAll(".word-head h3")].map((h) => h.textContent).join(" | "),
      })));
      same(got.length, want.lines.length, where + " lines");
      want.lines.forEach((line, i) => {
        const seg = line.segmentations[0];
        same(got[i].divided, seg.padaccheda.text, where + " divided line " + (i + 1));
        same(got[i].blocks, seg.words.length, where + " word blocks of line " + (i + 1));
        same(got[i].heads, seg.padaccheda.text, where + " word headings of line " + (i + 1));
      });
      same(await page.$$eval("#lines img", (x) => x.length), 0, where + " markup stays text");
      if (want.message) {
        check((await page.textContent("#notices")).includes(want.message), where + " message shown");
      }
    }
    await sound(page, where);
    if (name !== "verse") {
      await page.screenshot({ path: join(OUT, `${v.name}-${name}.png`), fullPage: true });
    }

    // everything that is folded, opened; then every other division, chosen
    if (name !== "empty") {
      for (let round = 0; round < 3; round++) {
        await page.$$eval("#lines [aria-expanded=false]", (bs) => bs.forEach((b) => b.click()));
      }
      await sound(page, where + " opened");
      await legible(page, where);
      if (["heart", "verse", "word"].includes(name)) {
        await page.screenshot({ path: join(OUT, `${v.name}-${name}-open.png`), fullPage: true });
      }
      const other = want.lines[0].segmentations.findIndex((s, i) =>
        i && s.padaccheda.text !== want.lines[0].segmentations[0].padaccheda.text);
      if (other > 0) {
        const target = want.lines[0].segmentations[other].padaccheda.text;
        await page.$$eval(".line:first-child .division", (bs, t) =>
          bs.find((b) => b.textContent === t).click(), target);
        same(await page.textContent(".line:first-child .divided"), target, where + " other division");
        same(await page.$$eval(".line:first-child .word", (x) => x.length),
          want.lines[0].segmentations[other].words.length, where + " blocks of the other division");
        const n = want.lines.reduce((sum, l, i) => sum + l.segmentations[i ? 0 : other].words.length, 0);
        check(new RegExp(`(^|, )${n} words?$`).test(await page.textContent("#results-title")),
          where + " word count of the other division", await page.textContent("#results-title"));
      }
    }
  }

  // a word of the divided line leads to its block
  await page.fill("#text", INPUTS[1][1]);
  await page.click("#analyse");
  await page.waitForFunction(() => document.querySelectorAll(".word").length === 7);
  await page.click(".divided button:nth-child(6)");
  await page.waitForTimeout(100);
  const top = await page.$eval(".word:nth-of-type(6)", (e) => e.getBoundingClientRect().top);
  check(top >= -1 && top < v.height / 2, v.name + " tapping a word scrolls to it", String(top));
  await page.screenshot({ path: join(OUT, `${v.name}-tapped.png`) });

  // the script switch keeps the result and changes its script
  const flip = script === "iast" ? "devanagari" : "iast";
  await page.click(`#script-switch [data-script=${flip}]`);
  const flipped = (await api(INPUTS[1][1], flip)).lines[0].segmentations[0].padaccheda.text;
  await page.waitForFunction((t) => document.querySelector(".divided").textContent === t, flipped, { timeout: 60000 })
    .then(() => check(true, ""), () => check(false, v.name + " script switch"));
  await sound(page, v.name + " switched script");
  await page.evaluate(() => window.scrollTo(0, document.getElementById("results").offsetTop));
  await page.screenshot({ path: join(OUT, `${v.name}-switched.png`) });
  await page.click(`#script-switch [data-script=${script}]`);

  // keys, history, panels
  await page.click("#clear");
  await page.click("#keys button >> nth=0");
  same(await page.inputValue("#text"), "ā", v.name + " letter key");
  same(errors.join("\n"), "", v.name + " console errors");
  errors.length = 0;
  for (const p of ["history", "settings", "about"]) {
    await page.click("#open-" + p);
    await page.waitForTimeout(150);
    await sound(page, v.name + " " + p);
    await page.screenshot({ path: join(OUT, `${v.name}-${p}.png`), fullPage: true });
    if (p === "history") same(await page.$$eval("#history-list button", (x) => x.length), INPUTS.length - 1, v.name + " history");
    same(await page.evaluate(() => window.sktOnBack()), true, v.name + " back key closes " + p);
  }
  same(await page.evaluate(() => window.sktOnBack()), false, v.name + " back key with nothing open");
  // the licence texts are placed by the app's build: only their absence may be reported here
  const rest = errors.filter((e) => !/404/.test(e));
  same(rest.join("\n"), "", v.name + " console errors in the panels");
  await context.close();
}

// The Android side, played by a stand-in for the bridge.
{
  const context = await browser.newContext({ viewport: { width: 412, height: 915 }, deviceScaleFactor: 2,
    hasTouch: true, isMobile: true, reducedMotion: "reduce" });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(() => {
    window.calls = [];
    const note = (name) => (...a) => { window.calls.push([name, ...a]); };
    window.clip = "rāmaḥ";
    window.SktBridge = { analyze: note("analyze"), info: note("info"), ready: note("ready"),
      retry: note("retry"), setTheme: note("setTheme"), systemTheme: () => window.system || "light",
      readClipboard: () => window.clip };
  });
  await page.goto(BASE + "/ui/");
  const calls = (n) => page.evaluate((x) => window.calls.filter((c) => c[0] === x), n);
  same((await calls("ready")).length, 1, "bridge: ready() called once");
  await page.evaluate(() => { window.system = "dark"; window.sktOnSystemTheme(); });
  same(await page.getAttribute("html", "data-theme"), "dark", "bridge: the system turns dark");
  same((await calls("setTheme")).pop()[1], "dark", "bridge: the window is told");
  await page.evaluate(() => { window.system = "light"; window.sktOnSystemTheme(); });
  await page.evaluate(() => window.sktOnEngineState("extracting", "Unpacking the dictionary, 40 per cent"));
  same(await page.textContent("#status-text"), "Unpacking the dictionary, 40 per cent", "bridge: progress text");
  await page.screenshot({ path: join(OUT, "bridge-extracting.png") });
  await page.click("#paste");
  same(await page.inputValue("#text"), "rāmaḥ", "bridge: paste");
  await page.click("#analyse");
  same((await calls("analyze")).length, 0, "bridge: nothing sent before the engine is ready");
  await page.evaluate(() => window.sktOnEngineState("loading", ""));
  await page.screenshot({ path: join(OUT, "bridge-loading.png") });
  await page.evaluate(() => window.sktOnEngineState("ready", ""));
  let sent = await calls("analyze");
  same(sent.length, 1, "bridge: the waiting text is sent when ready");
  same(typeof sent[0][1], "string", "bridge: the request id is a string");
  same(sent[0][2], "rāmaḥ", "bridge: text");
  same(sent[0][3], JSON.stringify({ scheme: "auto", script: "iast", k: 3 }), "bridge: options");
  await page.waitForTimeout(4300);
  check(/seconds/.test(await page.textContent("#status-text")), "bridge: a slow answer shows the time");
  await page.screenshot({ path: join(OUT, "bridge-working.png") });
  const answer = JSON.stringify(await api("rāmaḥ", "iast"));
  await page.evaluate(([id, a]) => window.sktOnResult(id, a), [sent[0][1], answer]);
  same(await page.textContent(".divided"), "rāmaḥ", "bridge: result");
  await page.evaluate(() => window.sktOnSharedText(" gacchati "));
  sent = await calls("analyze");
  same(sent.length === 2 && sent[1][2], "gacchati", "bridge: shared text is analysed");
  await page.evaluate((id) => window.sktOnResult(id, '{"ok":false,"error":"A sentence."}'), sent[1][1]);
  same(await page.textContent("#status-text"), "A sentence.", "bridge: error shown");
  await page.fill("#text", "typed by hand");
  await page.evaluate(() => window.sktOnSharedText("rāmo’pi"));
  sent = await calls("analyze");
  same(sent[2][2], "rāmo’pi", "bridge: shared text replaces a typed one");
  await page.evaluate((id) => window.sktOnResult(id, '{"ok":false,"error":"A sentence."}'), sent[2][1]);
  await page.click("#open-history");
  same(await page.textContent("#history-list button"), "typed by hand", "bridge: the typed text is in the history");
  await page.evaluate(() => window.sktOnBack());
  await page.evaluate(() => window.sktOnEngineState("error", "The dictionary could not be unpacked."));
  check(await page.isVisible("#retry"), "bridge: retry offered");
  await sound(page, "bridge error");
  await page.screenshot({ path: join(OUT, "bridge-error.png") });
  await page.click("#retry");
  same((await calls("retry")).length, 1, "bridge: retry() called");
  await page.route("**/licenses/**", (r) => r.fulfill(r.request().url().endsWith("index.json")
    ? { json: [{ title: "A licence", file: "a.txt" }] } : { body: "The <b>text</b> of it." }));
  await page.click("#open-about");
  await page.click("#licences .fold");
  await page.waitForFunction(() => document.querySelector(".licence").textContent === "The <b>text</b> of it.");
  check(true, "bridge: licence text opened");
  same(errors.join("\n"), "", "bridge: console errors");
  await context.close();
}

// Waiting, failing and changing one's mind, with a clock that can be moved on.
async function scene(name, body) {
  const context = await browser.newContext({ viewport: { width: 360, height: 740 }, deviceScaleFactor: 2,
    hasTouch: true, isMobile: true, reducedMotion: "reduce" });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.clock.install();
  await page.addInitScript(() => {
    window.calls = [];
    const note = (what) => (...a) => { window.calls.push([what, ...a]); };
    window.SktBridge = { analyze: note("analyze"), info: note("info"), ready: note("ready"),
      retry: note("retry"), readClipboard: () => window.clip };
  });
  await page.goto(BASE + "/ui/");
  await body({
    page,
    state: (s, m) => page.evaluate(([a, b]) => window.sktOnEngineState(a, b), [s, m || ""]),
    sent: () => page.evaluate(() => window.calls.filter((c) => c[0] === "analyze")),
    status: async () => (await page.isVisible("#status")) ? page.textContent("#status-text") : "",
    ask: async (text) => { await page.fill("#text", text); await page.click("#analyse"); },
    answer: async (call, raw) => {
      const text = raw || JSON.stringify(await (await fetch(BASE + "/api/analyze", { method: "POST",
        body: JSON.stringify({ text: call[2], options: JSON.parse(call[3]) }) })).json());
      await page.evaluate(([id, t]) => window.sktOnResult(id, t), [call[1], text]);
    },
    is: (a, b, what) => same(a, b, name + ": " + what),
    ok: (x, what, detail) => check(x, name + ": " + what, detail),
    shot: (file) => page.screenshot({ path: join(OUT, file + ".png") }),
  });
  same(errors.join("\n"), "", name + ": page errors");
  await context.close();
}

await scene("paste", async ({ page, state, sent, ask, answer, is }) => {
  const paste = async (text) => {
    await page.evaluate((t) => { window.clip = t; }, text);
    await page.click("#paste");
    return page.inputValue("#text");
  };
  await state("ready");
  await page.fill("#text", "rāmaḥ vanam");
  is(await paste("yogaḥ karmasu"), "rāmaḥ vanam\nyogaḥ karmasu", "a new line after other text");
  await page.evaluate(() => document.getElementById("text").setSelectionRange(0, 0));
  is(await paste("atha"), "atha\nrāmaḥ vanam\nyogaḥ karmasu", "a new line before other text");
  await page.evaluate(() => document.getElementById("text").setSelectionRange(5, 10));
  is(await paste("sītā"), "atha\nsītā vanam\nyogaḥ karmasu", "a selected part is replaced");
  await page.fill("#text", "rāmaḥ ");
  is(await paste("vanam"), "rāmaḥ vanam", "nothing added after a space");
  await ask("rāmaḥ vanam");
  await answer((await sent())[0]);
  is(await paste("yogaḥ karmasu"), "yogaḥ karmasu", "an analysed text is replaced");
});

await scene("no answer", async ({ page, state, sent, status, ask, answer, is, ok, shot }) => {
  await state("ready");
  await ask("rāmaḥ");
  await page.clock.runFor(20000);
  ok(await page.isHidden("#stop"), "no hurry after 20 seconds");
  await page.clock.runFor(12000);
  ok(/unusually long/.test(await status()), "said after 30 seconds", await status());
  ok(await page.isVisible("#stop"), "a way to stop waiting");
  await sound(page, "no answer");
  await shot("bridge-overdue");
  await page.click("#stop");
  is(await page.textContent("#analyse"), "Analyse", "stopped");
  ok(/Stopped waiting/.test(await status()), "stopped, in words", await status());
  await shot("bridge-stopped");
  await answer((await sent())[0]);
  is(await page.textContent(".divided"), "rāmaḥ", "a late answer is still shown");
  is(await status(), "", "and the status is cleared");
  await ask("vanam");
  await page.clock.runFor(31000);
  await page.click("#stop");
  await ask("gacchati");
  is((await sent()).length, 3, "after stopping, a new text is sent at once");
  await answer((await sent())[1]);
  ok(await page.isHidden("#results"), "the late answer to another text is not shown");
  await answer((await sent())[2]);
  is(await page.textContent(".divided"), "gacchati", "the new text is answered");
});

await scene("no start", async ({ page, state, sent, status, ask, is, ok, shot }) => {
  await page.clock.runFor(60000);
  await state("extracting", "Unpacking, 50 per cent");
  await page.clock.runFor(60000);
  is(await status(), "Unpacking, 50 per cent", "a progress report puts the notice off");
  await page.clock.runFor(31000);
  ok(/unusually long/.test(await status()), "said without a text too", await status());
  ok(await page.isVisible("#retry") && await page.isHidden("#stop"), "try again, nothing to stop");
  await ask("rāmaḥ");
  await page.clock.runFor(1000);
  ok(await page.isVisible("#stop"), "a waiting text can be taken back");
  await sound(page, "no start");
  await shot("bridge-start-overdue");
  await page.click("#retry");
  is(await page.evaluate(() => window.calls.filter((c) => c[0] === "retry").length), 1, "retry() called");
  is(await status(), "Loading the dictionary. Your text will be analysed as soon as it is ready.", "waiting anew");
  await state("ready");
  is((await sent()).length, 1, "a late start is accepted");
});

await scene("failed start", async ({ page, state, sent, ask, is }) => {
  await ask("rāmaḥ");
  await state("error");
  is(await page.textContent("#analyse"), "Analyse", "not shown as working");
  await page.click("#retry");
  await state("ready");
  is((await sent()).map((c) => c[2]).join(), "rāmaḥ", "the waiting text is sent after the retry");
  await state("error");
  await state("ready");
  is((await sent()).map((c) => c[2]).join(), "rāmaḥ,rāmaḥ", "a request lost in a failure is sent again");
});

await scene("impatience", async ({ page, state, sent, status, ask, answer, is, ok }) => {
  await state("ready");
  await ask("rāmaḥ");
  for (let i = 0; i < 3; i++) await page.click("#analyse");
  is((await sent()).length, 1, "four taps, one request");
  await answer((await sent())[0]);
  is((await sent()).length, 1, "and none after its answer");
  is(await page.textContent(".divided"), "rāmaḥ", "which is shown");
  await ask("rāmaḥ");
  await ask("vanam");
  await ask("gacchati");
  is((await sent()).length, 2, "another text waits for the running request");
  await answer((await sent())[1]);
  is((await sent()).map((c) => c[2]).join(), "rāmaḥ,rāmaḥ,gacchati", "only the newest is sent");
  ok(await page.isHidden("#results"), "the overtaken answer is not shown");
  await answer((await sent())[2]);
  is(await page.textContent(".divided"), "gacchati", "the newest is answered");
  await ask("vanam");
  await page.click("#clear");
  is(await status(), "", "clear stops the waiting");
  is(await page.textContent("#analyse"), "Analyse", "clear frees the button");
  await answer((await sent())[3]);
  ok(await page.isHidden("#results") && await page.isVisible("#welcome"), "no result under an empty field");
});

await scene("odd answers", async ({ page, state, sent, status, ask, answer, is, ok }) => {
  await state("ready");
  for (const raw of ["{oops", "null", '{"ok":true}', '{"ok":true,"lines":[{}],"warnings":[]}']) {
    await ask("rāmaḥ");
    await answer((await sent()).pop(), raw);
    is(await status(), "The analyser gave an answer that could not be read.", raw);
    ok(await page.isHidden("#results"), raw + " shows no result");
  }
  await ask("rāmaḥ");
  await answer((await sent()).pop(), '{"ok":false,"error":"A sentence.","detail":"PanicException"}');
  is(await status(), "A sentence.", "the detail is not for the reader");
});

await scene("settings", async ({ page, state, sent, ask, answer, is, ok, shot }) => {
  await state("ready");
  await page.evaluate(() => {
    const id = window.calls.find((c) => c[0] === "info")[1];
    window.sktOnResult(id, JSON.stringify({ ok: true, version: "0", schemes: [
      { id: "auto", label: "Detect automatically" }, { id: "hk", label: "Harvard-Kyoto (rAmaH)" },
      { id: "itrans", label: "ITRANS (raamaH)" }] }));
  });
  await ask("rAmaH");
  await answer((await sent())[0]);
  is(await page.textContent("#read-note"), "Read as Harvard-Kyoto (rAmaH). Change", "the guess is told");
  await shot("bridge-read-as");
  await page.click("#read-note");
  await page.click("[data-scheme=itrans]");
  await page.click("#settings .back");
  is((await sent()).length, 2, "the shown text is read again");
  is(JSON.parse((await sent())[1][3]).scheme, "itrans", "in the chosen script");
  await answer((await sent())[1]);
  ok(await page.isHidden("#read-note"), "a chosen script is no guess");
  await page.click("#open-settings");
  await page.click("#settings .back");
  is((await sent()).length, 2, "nothing is sent when nothing has changed");
});

await scene("reload", async ({ page, state, sent, ask, answer, is, ok }) => {
  await state("ready");
  await ask("rāmaḥ");
  await answer((await sent())[0]);
  await page.reload();
  is((await sent()).length, 0, "nothing sent before the engine is ready");
  await state("ready");
  is((await sent()).map((c) => c[2]).join(), "rāmaḥ", "an open result is made again");
  await answer((await sent())[0]);
  is(await page.textContent(".divided"), "rāmaḥ", "and shown");
  await page.fill("#text", "vanam");
  await page.reload();
  await state("ready");
  is((await sent()).length, 0, "a text not yet analysed is only kept");
  is(await page.inputValue("#text"), "vanam", "the draft");
  ok(await page.isVisible("#welcome"), "with the start page");
});

// A verse passage as long as the analyser takes: an overview, not a scroll of sixty screens.
await scene("passage", async ({ page, state, sent, ask, answer, is, ok, shot }) => {
  await state("ready");
  const text = fixture.slice(0, 12).map((r) => r[1]).join("\n");
  await ask(text);
  await answer((await sent())[0]);
  is(await page.$$eval(".divided", (x) => x.length) >= 12, true, "every line divided");
  const high = await page.evaluate(() => document.documentElement.scrollHeight / innerHeight);
  ok(high < 6, "twelve lines within six screens", high.toFixed(1));
  await shot("bridge-passage");
  await page.click(".line:nth-child(3) > .fold");
  await page.click("#script-switch [data-script=devanagari]");
  await answer((await sent())[1]);
  is(await page.$$eval(".line", (ls) => ls.findIndex((l) => l.querySelector(".word"))), 2,
    "the open line stays open in the other script");
});

await browser.close();
console.log(`${checks - failures} of ${checks} checks passed; screenshots in ${OUT}`);
process.exit(failures ? 1 : 0);
