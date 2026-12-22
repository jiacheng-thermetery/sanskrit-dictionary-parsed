/* The interface. ES2018, no libraries. Text from the analyser or the reader enters the page
   only through text nodes. */
(function () {
  "use strict";

  var HISTORY_MAX = 50;
  var KEYS = ["ā", "ī", "ū", "ṛ", "ṝ", "ḷ", "ṃ", "ḥ", "ṅ", "ñ", "ṭ", "ḍ", "ṇ", "ś", "ṣ"];
  var EXAMPLES = [
    "dharmakṣetre kurukṣetre samavetā yuyutsavaḥ",
    "ahiṃsā paramo dharmaḥ",
    "वसुधैव कुटुम्बकम्"
  ];
  /* Milliseconds after which the page says that it takes unusually long and offers a way out.
     Start-up is counted from the last sign of life, so progress reports put it off. */
  var SLOW = { analysis: 30000, start: 90000 };
  var UNREADABLE = "The analyser gave an answer that could not be read.";
  var SOURCE_NAMES = { dcs: "DCS", builtin: "Glossary", dhatupatha: "Dhātupāṭha", mw: "Monier-Williams" };

  function $(id) { return document.getElementById(id); }

  /* -- small tools ------------------------------------------------------- */

  function el(tag, cls) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    for (var i = 2; i < arguments.length; i++) {
      var child = arguments[i];
      if (child === null || child === undefined || child === "") continue;
      node.appendChild(typeof child === "object" ? child : document.createTextNode(String(child)));
    }
    return node;
  }
  function button(cls) {
    var node = el.apply(null, ["button"].concat(Array.prototype.slice.call(arguments)));
    node.type = "button";
    return node;
  }
  function empty(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  /* Sanskrit in the script of the result, marked as such for fonts and screen readers. */
  function sa(tag, cls) {
    var node = el.apply(null, arguments);
    node.lang = view.script === "devanagari" ? "sa" : "sa-Latn";
    return node;
  }
  function count(n, one, many) { return n + " " + (n === 1 ? one : many); }
  /* The text up to the first semicolon that is not inside brackets. */
  function firstSense(text) {
    var depth = 0;
    for (var i = 0; i < text.length; i++) {
      var c = text.charAt(i);
      if (c === "(" || c === "[") depth++;
      else if (c === ")" || c === "]") depth = Math.max(0, depth - 1);
      else if (c === ";" && !depth && /\s/.test(text.charAt(i + 1))) return text.slice(0, i);
    }
    return text;
  }

  var memory = {};
  var store = {
    get: function (key, fallback) {
      try {
        var raw = window.localStorage.getItem("skt." + key);
        if (raw !== null) return JSON.parse(raw);
      } catch (e) { /* no storage: this session only */ }
      return key in memory ? memory[key] : fallback;
    },
    set: function (key, value) {
      memory[key] = value;
      try { window.localStorage.setItem("skt." + key, JSON.stringify(value)); } catch (e) { /* as above */ }
    }
  };

  /* -- the bridge: the only place that knows where the analyser is -------- */

  var bridge = (function () {
    var app = window.SktBridge || null;
    var waiting = {};
    var last = 0;

    function has(name) { return !!app && typeof app[name] === "function"; }
    function answer(id, json) {
      var done = waiting[id];
      if (!done) return;
      delete waiting[id];
      var data;
      try { data = typeof json === "string" ? JSON.parse(json) : json; } catch (e) { data = null; }
      done(data && typeof data === "object" ? data
        : { ok: false, error: UNREADABLE });
    }
    function ask(url, init, id) {
      window.fetch(url, init).then(function (r) { return r.text(); }).then(
        function (t) { answer(id, t); },
        function () { answer(id, { ok: false, error: "The analyser does not answer. Is the server running?" }); });
    }
    window.sktOnResult = function (id, json) { answer(id, json); };

    return {
      inApp: !!app,
      has: has,
      call: function (name) { if (has(name)) { try { return app[name](); } catch (e) { /* optional */ } } return undefined; },
      analyze: function (text, options, done) {
        var id = String(++last);
        waiting[id] = done;
        if (app) {
          try { app.analyze(id, text, JSON.stringify(options)); }
          catch (e) { answer(id, { ok: false, error: "The analyser could not be reached." }); }
        } else {
          ask("/api/analyze", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: text, options: options }) }, id);
        }
      },
      info: function (done) {
        var id = String(++last);
        waiting[id] = done;
        if (has("info")) { try { app.info(id); } catch (e) { delete waiting[id]; } }
        else if (!app) ask("/api/info", undefined, id);
      }
    };
  })();

  /* -- state -------------------------------------------------------------- */

  var settings = { script: store.get("script", "iast"), scheme: store.get("scheme", "auto") };
  var engine = { state: bridge.inApp ? "loading" : "ready", message: "", since: Date.now() };
  var view = { text: "", script: settings.script, scheme: settings.scheme, data: null,
    chosen: {}, open: {} };  // by line: the division chosen, whether its words are open
  /* What the reader is waiting for: {text, keep, quiet, sent, options, since}. "keep": the same
     result in another script; "quiet": do not move the page to it. */
  var job = null;
  var flight = null;       // the request the analyser has now; there is never a second one
  var timer = null;
  var info = null;

  var input = $("text");
  var results = $("results");

  /* -- status line --------------------------------------------------------- */

  /* kind: "busy", "bad" or "plain"; the buttons to offer: retry, stop */
  function showStatus(text, kind, retry, stop) {
    $("status").hidden = !text;
    $("status").classList.toggle("bad", kind === "bad");
    $("track").hidden = kind !== "busy";
    if ($("status-text").textContent !== text) $("status-text").textContent = text;
    $("retry").hidden = !((retry || engine.state === "error") && bridge.has("retry"));
    $("stop").hidden = !stop;
  }

  function refreshStatus() {
    var failed = engine.state === "error";
    var starting = !failed && engine.state !== "ready";
    var text = "";
    window.clearTimeout(timer);
    $("analyse").textContent = job && !failed ? "Working" : "Analyse";
    if (failed) {
      showStatus(engine.message || "The analyser could not be started. Please close the app and open it again.",
        "bad", true, false);
      return;
    }
    if (!starting && !job) { showStatus("", "busy"); return; }
    var waited = Date.now() - (starting ? engine.since : job.since);
    var left = (starting ? SLOW.start : SLOW.analysis) - waited;
    if (starting && left <= 0) {
      text = "Starting takes unusually long. You can go on waiting, or close the app and open it again.";
    } else if (engine.state === "extracting") {
      text = engine.message || "Unpacking the dictionary. This happens only the first time.";
    } else if (starting) {
      text = engine.message || "Loading the dictionary.";
    }
    if (starting && job) text += " Your text will be analysed as soon as it is ready.";
    if (!starting) {
      var seconds = Math.floor(waited / 1000);
      text = seconds < 3 ? "Analysing" : "Analysing, " + seconds + " seconds so far";
      if (left <= 0) text += ". This takes unusually long. A shorter piece of the text may be quicker.";
    }
    showStatus(text, "busy", starting && left <= 0, !!job && left <= 0);
    if (job) timer = window.setTimeout(refreshStatus, 1000);
    else if (left > 0) timer = window.setTimeout(refreshStatus, left);
  }

  window.sktOnEngineState = function (state, message) {
    engine.state = state;
    engine.message = message || "";
    engine.since = Date.now();
    if (state === "error") {
      flight = null;
      if (job) job.sent = false;         // it is sent when the analyser is ready after all
      results.classList.remove("stale");
    }
    if (state === "ready" && job && !job.sent) job.since = Date.now();
    refreshStatus();
    if (state === "ready") {
      if (!info) loadInfo();
      send();
    }
  };

  /* -- asking ---------------------------------------------------------------- */

  function options() {
    return { scheme: settings.scheme, script: settings.script, k: 3 };
  }
  /* Whether the running request asks for something else than the settings now say. */
  function outdated() { return job.sent && job.options !== JSON.stringify(options()); }

  function analyse(text, keep, quiet) {
    if (!text.trim()) {
      results.hidden = true;
      cancel();
      if (engine.state !== "error") {
        if (engine.state === "ready") showStatus("Type or paste a word or a line of Sanskrit first.", "plain");
        input.focus();
      }
      return;
    }
    if (job && job.text === text && !outdated()) {     // a second tap
      job.quiet = job.quiet && !!quiet;
      return;
    }
    job = { text: text, keep: !!keep, quiet: !!quiet, sent: false, options: "", since: Date.now() };
    if (engine.state !== "error") {
      $("welcome").hidden = true;
      if (keep || view.text === text) results.classList.add("stale");
      else results.hidden = true;
    }
    if (!keep) input.blur();
    refreshStatus();
    send();
  }

  /* A setting has changed: what is being analysed is asked for again. */
  function resend() {
    if (outdated()) job = Object.assign({}, job, { sent: false });
    send();
  }

  function cancel() {
    job = null;
    results.classList.remove("stale");
    if (results.hidden) {
      $("welcome").hidden = false;
      store.set("shown", "");
    }
    refreshStatus();
  }

  function send() {
    if (!job || job.sent || flight || engine.state !== "ready") return;
    var mine = job;
    var asked = options();
    var request = flight = {};
    mine.sent = true;
    mine.options = JSON.stringify(asked);
    bridge.analyze(mine.text, asked, function (data) {
      if (flight === request) flight = null;
      // an answer the reader has stopped waiting for is still welcome while its text stands there
      var late = mine.stopped && !job && input.value === mine.text;
      if (job !== mine && !late) { send(); return; }
      job = null;
      refreshStatus();
      results.classList.remove("stale");
      if (data.ok && data.state === "empty") { analyse("", false); return; }
      try {
        if (data.ok) show(mine, asked, data);
      } catch (e) {
        window.console.error("sktwords: " + e);
        data = { ok: false, error: UNREADABLE };
      }
      if (!data.ok) {
        if (data.detail) window.console.warn("sktwords: " + data.detail);
        view.data = null;
        view.text = "";
        results.hidden = true;
        store.set("shown", "");
        showStatus(data.error || "Something went wrong.", "bad");
        return;
      }
      if (!mine.keep && !mine.quiet && !late) {
        results.focus({ preventScroll: true });
        scrollTo(results);
      }
    });
  }

  function show(mine, asked, data) {
    if (!mine.keep) { view.chosen = {}; view.open = {}; }
    view.text = mine.text;
    view.script = asked.script;
    view.scheme = asked.scheme;
    view.data = data;
    render();
    $("welcome").hidden = true;
    store.set("shown", mine.text);
    if (data.lines.length && !mine.keep) remember(mine.text);
  }

  function scrollTo(node) {
    var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    try { node.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" }); }
    catch (e) { node.scrollIntoView(true); }
  }

  /* -- the result --------------------------------------------------------------- */

  function render() {
    var data = view.data;
    empty($("notices"));
    empty($("lines"));
    if (data.message) $("notices").appendChild(el("p", "notice", data.message));
    data.warnings.forEach(function (w) {
      $("notices").appendChild(el("p", "notice", w.charAt(0).toUpperCase() + w.slice(1) + "."));
    });
    data.lines.forEach(function (line, i) {
      var article = el("article", "line");
      $("lines").appendChild(article);
      renderLine(article, line, i);
    });
    renderTitle();
    results.hidden = false;
    markChoices();
  }

  function renderTitle() {
    var lines = view.data.lines;
    var words = 0;
    lines.forEach(function (line, i) { words += line.segmentations[view.chosen[i] || 0].view.words.length; });
    $("results-title").textContent = !lines.length ? "Nothing to analyse"
      : (lines.length > 1 ? lines.length + " lines, " : "") + count(words, "word", "words");
  }

  /* One line. In a passage its words are folded, so that the page shows how the whole of it
     divides; tapping a word opens them. */
  function renderLine(article, line, index) {
    var chosen = view.chosen[index] || 0;
    var seg = line.segmentations[chosen];
    var blocks = [];
    var open = null;
    empty(article);
    var typed = el("p", "typed", line.input);
    article.appendChild(typed);

    var divided = sa("p", "divided");
    seg.view.words.forEach(function (w, i) {
      var b = button(w.compound ? "joined" : w.last.analysed ? "" : "unread");
      appendParts(b, w.parts);
      b.addEventListener("click", function () {
        if (open) open(true);
        blocks[i].focus({ preventScroll: true });
        Array.prototype.forEach.call(document.querySelectorAll(".found"), function (x) {
          x.classList.remove("found");
        });
        void blocks[i].offsetWidth;        // restarts the highlight
        blocks[i].classList.add("found");
        scrollTo(blocks[i]);
      });
      divided.appendChild(b);
      if (i < seg.view.words.length - 1) {
        b.appendChild(el("span", "rule", " |"));       // the bar stays with the word before it
        divided.appendChild(document.createTextNode(" "));
      }
    });
    article.appendChild(divided);

    function fill(into) {
      divisions(into, article, line, index, chosen);
      blocks = seg.view.words.map(wordBlock);
      blocks.forEach(function (b) {
        b.querySelector(".turn").addEventListener("click", function () { scrollTo(typed); });
        into.appendChild(b);
      });
    }
    if (view.data.lines.length < 2) { fill(article); return; }
    var others = line.segmentations.some(function (s) { return s.padaccheda.text !== seg.padaccheda.text; });
    open = fold(article, count(seg.view.words.length, "word", "words") + (others ? " and other divisions" : ""),
      fill, function (now) { view.open[index] = now; });
    if (view.open[index]) open(true);
  }

  /* A word at its joints: "ārya-avalokiteśvaraḥ" may break after each hyphen. */
  function appendParts(node, parts) {
    parts.forEach(function (p, i) {
      if (i) {
        node.appendChild(el("span", "joint", "-"));
        node.appendChild(document.createElement("wbr"));
      }
      node.appendChild(document.createTextNode(p));
    });
  }

  function divisions(into, article, line, index, chosen) {
    var seen = {};
    var likely = [];
    var unlikely = [];
    seen[line.segmentations[chosen].padaccheda.text] = true;
    line.segmentations.forEach(function (seg, i) {
      if (seen[seg.padaccheda.text]) return;
      seen[seg.padaccheda.text] = true;
      (seg.view.plausible ? likely : unlikely).push(i);
    });
    if (!likely.length && !unlikely.length) return;
    var here = {};
    line.segmentations[chosen].view.words.forEach(function (w) { here[w.label] = true; });

    function choice(i) {
      var b = button("division");
      b.lang = view.script === "devanagari" ? "sa" : "sa-Latn";
      line.segmentations[i].view.words.forEach(function (w, k) {
        if (k) {
          b.appendChild(el("span", "rule", " |"));      // the bar stays at the end of a row
          b.appendChild(document.createTextNode(" "));
        }
        var word = el(here[w.label] ? "span" : "b", "");
        appendParts(word, w.parts);
        b.appendChild(word);
      });
      b.addEventListener("click", function () {
        view.chosen[index] = i;
        renderLine(article, line, index);
        renderTitle();
        scrollTo(article);
      });
      return b;
    }
    var box = el("div", "divisions");
    if (likely.length) {
      box.appendChild(el("h3", "", chosen ? "Go back to the first division, or choose another"
        : "Could also be divided"));
      box.appendChild(choice(likely[0]));
    }
    var rest = likely.slice(1).concat(unlikely);
    if (rest.length) {
      var label = likely.length > 1 ? count(rest.length, "more division", "more divisions")
        : count(rest.length, "less likely division", "less likely divisions");
      fold(box, label, function (into) {
        rest.forEach(function (i) { into.appendChild(choice(i)); });
      });
    }
    into.appendChild(box);
  }

  /* A control that opens what `fill` puts into its box, made when first opened. The answer
     is a function that opens (true) or closes it; `told` hears of every change. */
  function fold(parent, label, fill, told) {
    var b = button("fold", el("span", "chevron"), el("span", "", label));
    var box = el("div", "folded");
    parent.appendChild(b);
    parent.appendChild(box);
    return toggle(b, box, fill, told);
  }
  function toggle(b, box, fill, told) {
    var filled = false;
    function set(open) {
      if (open && !filled) { fill(box); filled = true; }
      box.hidden = !open;
      b.setAttribute("aria-expanded", String(open));
      if (told) told(open);
    }
    b.setAttribute("aria-expanded", "false");
    box.hidden = true;
    b.addEventListener("click", function () { set(box.hidden); });
    return set;
  }

  function wordBlock(w) {
    var block = el("section", "word");
    block.tabIndex = -1;
    var title = sa("h3", "");
    appendParts(title, w.parts);
    var up = button("turn");
    up.setAttribute("aria-label", "Back to the line");
    up.appendChild(arrow());
    block.appendChild(el("div", "word-head", title, up));
    if (w.within) block.appendChild(el("p", "printed", "printed in ", sa("span", "sa", w.within)));
    else if (w.printed !== w.label && w.printed !== w.parts.join("")) {
      block.appendChild(el("p", "printed", "printed ", sa("span", "sa", w.printed)));
    }
    if (!w.compound) {
      reading(block, w.last, w.label);
      return block;
    }
    block.appendChild(el("p", "gram", "compound of " + w.parts.length + " members"));
    var nest = el("div", "nest");
    w.members.forEach(function (m) { nest.appendChild(memberBlock(m)); });
    var last = el("div", "member", sa("h4", "", w.last.label));
    reading(last, w.last, w.last.label);
    nest.appendChild(last);
    block.appendChild(nest);
    return block;
  }

  function arrow() {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    var path = document.createElementNS(ns, "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", "M12 19V5.5M6 11l6-6 6 6");
    svg.appendChild(path);
    return svg;
  }

  function unread(node) {
    node.appendChild(el("p", "unread-note", "No analysis found."));
    node.appendChild(el("p", "note", "It may be a rare word or a name, a misprint, or not Sanskrit."));
  }

  function memberBlock(m) {
    var box = el("div", "member", sa("h4", "", m.label, el("span", "joint", "-")));
    if (!m.analysed) { unread(box); return box; }
    if (m.lemma) box.appendChild(el("p", "gram", sa("span", "lemma", m.lemma)));
    box.appendChild(m.gloss ? el("p", "meaning", m.gloss) : noMeaning());
    m.notes.forEach(function (n) { box.appendChild(el("p", "note", derivation(n))); });
    if (m.others.length) {
      fold(box, count(m.others.length, "other reading", "other readings"), function (into) {
        m.others.forEach(function (o) {
          into.appendChild(el("p", "other-plain", sa("span", "sa", o.lemma), o.gloss ? "  " + o.gloss : ""));
        });
      });
    }
    return box;
  }
  function derivation(text) { return unbroken(text.replace(/^<-\s*/, "from ")); }
  /* The hyphen of a suffix ("-ya") stays with it at the end of a row. */
  function unbroken(text) { return text.replace(/(^|\s)-(?=\S)/g, "$1\u2011"); }

  function grammar(tag, r, label) {
    var line = el(tag, "gram");
    if (!(r.parse === "indeclinable" && r.lemma === label)) {
      line.appendChild(sa("span", "lemma", r.lemma));
      line.appendChild(document.createTextNode(" "));
      if (r.tag) {
        line.appendChild(el("span", "tag", r.tag));
        line.appendChild(document.createTextNode(" "));
      }
    }
    line.appendChild(el("span", "parse", unbroken(r.parse_long.replace(/\//g, " or "))));
    return line;
  }

  function noMeaning() { return el("p", "no-meaning", "No meaning in the dictionary."); }

  function meaning(r) {
    if (!r.meaning) return noMeaning();
    var p = el("p", "meaning", r.meaning.of && r.meaning.of !== r.lemma ? sa("span", "of", r.meaning.of + " ") : null, r.meaning.text);
    if (r.meaning.source) {
      p.appendChild(document.createTextNode(" "));
      p.appendChild(el("span", "source", SOURCE_NAMES[r.meaning.source] || r.meaning.source));
    }
    return p;
  }

  function pieces(r) {
    if (!r.rows.length || (r.rows.length === 1 && r.rows[0].repeats)) return null;
    var grid = el("div", "pieces");
    r.rows.forEach(function (row) {
      if (row.kind === "derivation") {
        grid.appendChild(el("p", "note", derivation(row.text)));
        return;
      }
      var gloss = row.repeats ? firstSense(row.gloss) : row.gloss;
      var role = row.label.indexOf(row.role) === 0 ? row.label       // "reduplication (perfect)"
        : row.role + (row.label ? ", " + row.label : "");
      grid.appendChild(sa("div", "form", row.form || "–"));
      grid.appendChild(el("div", "what", gloss, el("span", "role", role)));
    });
    return grid;
  }

  function reading(node, head, label) {
    if (!head.analysed) { unread(node); return; }
    var best = head.readings[0];
    [grammar("p", best, label), meaning(best), pieces(best)].forEach(function (part) {
      if (part) node.appendChild(part);
    });
    var others = head.readings.slice(1);
    if (!others.length) return;
    fold(node, count(others.length, "other reading", "other readings"), function (into) {
      var heading = false;
      others.forEach(function (r, i) {
        if (!r.shown && !heading) {
          heading = true;
          into.appendChild(el("h5", "", "Less likely"));
        }
        into.appendChild(other(r, label));
      });
    });
  }

  function other(r, label) {
    var box = el("div", "other");
    var line = grammar("span", r, label);
    if (r.meaning) line.appendChild(el("span", "gloss", firstSense(r.meaning.text)));
    var more = pieces(r);
    if (!more) {
      box.appendChild(el("div", "other-plain", line));
      return box;
    }
    var b = button("other-head", line, el("span", "chevron"));
    var body = el("div", "other-body");
    toggle(b, body, function (into) {
      if (r.meaning && firstSense(r.meaning.text) !== r.meaning.text) into.appendChild(meaning(r));
      into.appendChild(more);
    });
    box.appendChild(b);
    box.appendChild(body);
    return box;
  }

  /* -- input -------------------------------------------------------------------- */

  function grow() {
    input.style.height = "auto";
    input.style.height = input.scrollHeight + "px";
  }
  function setText(text) {
    input.value = text;
    changed();
  }
  /* Another text takes the place of the one in the field, which nobody has cleared: one that
     was not analysed yet is kept in the history. */
  function replaceText(text) {
    var old = input.value.trim();
    if (old && old !== text.trim() && history().indexOf(old) < 0) remember(old);
    setText(text);
  }
  function changed() {
    grow();
    store.set("draft", input.value);
  }
  function insert(text) {
    var a = input.selectionStart;
    var b = input.selectionEnd;
    input.focus({ preventScroll: true });
    input.setRangeText(text, a, b, "end");
    changed();
  }

  KEYS.forEach(function (ch) {
    var b = button("", ch);
    b.lang = "sa-Latn";
    b.addEventListener("mousedown", function (e) { e.preventDefault(); });   // the keyboard stays open
    b.addEventListener("click", function () { insert(ch); });
    $("keys").appendChild(b);
  });

  input.addEventListener("input", changed);
  ["focus", "blur"].forEach(function (name) {
    input.addEventListener(name, function () {
      input.parentNode.classList.toggle("typing", name === "focus");
    });
  });
  /* Enter analyses from a real keyboard; on a touch keyboard it starts a new line. A touch
     keyboard reports its letters without saying which they are (key code 229). */
  var touch = !!window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  var realKeys = !touch;
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter") {
      if (realKeys && !e.shiftKey && !e.isComposing) { e.preventDefault(); analyse(input.value); }
    } else if (e.keyCode === 229 || e.key === "Unidentified") realKeys = false;
    else if (e.key && e.key.length === 1) realKeys = true;
  });
  $("analyse").addEventListener("click", function () { analyse(input.value); });
  $("clear").addEventListener("click", function () {
    setText("");
    cancel();
    input.focus();
  });
  $("stop").addEventListener("click", function () {
    if (!job) return;
    job.stopped = true;
    flight = null;                       // whatever became of it, the next request may go
    cancel();
    if (engine.state === "ready") {
      showStatus("Stopped waiting. Your text is still in the field. If the analyser does not answer the next "
        + "time either, close the app and open it again.", "plain");
    }
  });
  /* Pasted text takes the place of a text that has been analysed; into any other text it goes
     as a line of its own, unless a selected part is replaced. */
  function paste(text) {
    var a = input.selectionStart;
    var b = input.selectionEnd;
    if (view.data && !results.hidden && input.value === view.text) input.select();
    else if (a === b) {
      if (/\S$/.test(input.value.slice(0, a)) && /^\S/.test(text)) text = "\n" + text;
      if (/^\S/.test(input.value.slice(b)) && /\S$/.test(text)) text += "\n";
    }
    insert(text);
  }
  $("paste").addEventListener("click", function () {
    function got(text) {
      if (text && text.trim()) paste(text);
      else showStatus("There is no text to paste.", "plain");
    }
    function refused() {
      input.focus();
      showStatus("Hold your finger on the text field and choose Paste.", "plain");
    }
    if (bridge.has("readClipboard")) got(bridge.call("readClipboard"));
    else if (navigator.clipboard && navigator.clipboard.readText) navigator.clipboard.readText().then(got, refused);
    else refused();
  });
  $("retry").addEventListener("click", function () {
    engine.state = "loading";
    engine.message = "";
    engine.since = Date.now();
    refreshStatus();
    bridge.call("retry");
  });
  window.sktOnSharedText = function (text) {
    if (typeof text !== "string" || !text.trim()) return;
    closePanel(true);
    replaceText(text.trim());
    analyse(input.value);
  };

  EXAMPLES.forEach(function (text) {
    var b = button("row-button", text);
    b.lang = /[\u0900-\u097f]/.test(text) ? "sa" : "sa-Latn";
    b.addEventListener("click", function () { replaceText(text); analyse(text); });
    $("examples").appendChild(b);
  });

  /* -- history -------------------------------------------------------------------- */

  function history() {
    var list = store.get("history", []);
    return Array.isArray(list) ? list.filter(function (x) { return typeof x === "string"; }) : [];
  }
  function remember(text) {
    text = text.trim();
    var list = history().filter(function (x) { return x !== text; });
    list.unshift(text);
    store.set("history", list.slice(0, HISTORY_MAX));
  }
  function renderHistory() {
    var list = history();
    var box = $("history-list");
    empty(box);
    if (!list.length) box.appendChild(el("p", "muted empty", "What you analyse is kept here, on this device only."));
    list.forEach(function (text) {
      var b = button("row-button", el("span", "clip", text));
      b.lang = "sa-Latn";
      b.addEventListener("click", function () { closePanel(); replaceText(text); analyse(text); });
      box.appendChild(b);
    });
    $("history-clear").hidden = !list.length;
    $("history-clear").textContent = "Clear history";
  }
  $("history-clear").addEventListener("click", function () {
    if (this.textContent === "Clear history") { this.textContent = "Tap again to clear it all"; return; }
    store.set("history", []);
    renderHistory();
  });

  /* -- settings --------------------------------------------------------------------- */

  function press(group, attribute, value) {
    Array.prototype.forEach.call($(group).querySelectorAll("button"), function (b) {
      b.setAttribute("aria-pressed", String(b.getAttribute(attribute) === value));
    });
  }
  function markChoices() {
    press("script-switch", "data-script", settings.script);
    press("setting-script", "data-script", settings.script);
    press("setting-theme", "data-theme-choice", window.sktTheme.get());
    press("setting-scheme", "data-scheme", settings.scheme);
    $("scheme-note").hidden = settings.scheme === "auto";
    $("scheme-note").textContent = "Read as " + schemeLabel(settings.scheme) + ". Change";
    // a detected script the reader could not guess from the letters
    var lines = view.data ? view.data.lines : [];
    var guessed = lines.filter(function (l) { return l.guessed; });
    var names = guessed.map(function (l) { return schemeLabel(l.scheme); })
      .filter(function (n, i, all) { return all.indexOf(n) === i; });
    $("read-note").hidden = !names.length;
    $("read-note").textContent = (guessed.length < lines.length ? "Partly read as " : "Read as ")
      + names.join(" and ") + ". Change";
  }
  function schemes() { return (info && info.schemes) || [{ id: "auto", label: "Detect automatically" }]; }
  function schemeLabel(id) {
    var found = schemes().filter(function (s) { return s.id === id; })[0];
    return found ? found.label : id;
  }
  function chooseScript(value) {
    if (settings.script === value) return;
    settings.script = value;
    store.set("script", value);
    markChoices();
    if (job) resend();
    else if (view.data && !results.hidden) analyse(view.text, true);
  }
  ["script-switch", "setting-script"].forEach(function (id) {
    Array.prototype.forEach.call($(id).querySelectorAll("button"), function (b) {
      b.addEventListener("click", function () { chooseScript(b.getAttribute("data-script")); });
    });
  });
  Array.prototype.forEach.call($("setting-theme").querySelectorAll("button"), function (b) {
    b.addEventListener("click", function () {
      window.sktTheme.set(b.getAttribute("data-theme-choice"));
      markChoices();
    });
  });
  function renderSchemes() {
    var box = $("setting-scheme");
    empty(box);
    schemes().forEach(function (s) {
      var b = button("", el("span", "dot"), el("span", "", s.label));
      b.setAttribute("data-scheme", s.id);
      b.addEventListener("click", function () {
        settings.scheme = s.id;
        store.set("scheme", s.id);
        markChoices();
      });
      box.appendChild(b);
    });
  }
  ["scheme-note", "read-note"].forEach(function (id) {
    $(id).addEventListener("click", function () { openPanel("settings"); });
  });
  /* Another input script was chosen in the settings: the text is read again. */
  function schemeChanged() {
    if (job) resend();
    else if (view.data && !results.hidden && view.scheme !== settings.scheme) analyse(view.text);
  }

  function loadInfo() {
    bridge.info(function (data) {
      if (!data.ok) return;
      info = data;
      $("version").textContent = "Version " + data.version;
      renderSchemes();
      markChoices();
    });
  }

  /* -- licences ------------------------------------------------------------------------ */

  var licencesLoaded = false;
  function getText(url) {
    return window.fetch(url).then(function (r) {
      if (!r.ok) throw new Error("missing");
      return r.text();
    });
  }
  function loadLicences() {
    if (licencesLoaded) return;
    var box = $("licences");
    var base = "../licenses/";
    function none() {
      empty(box);
      box.appendChild(el("p", "muted", "The licence texts are not part of this copy."));
    }
    empty(box);
    getText(base + "index.json").catch(function () {
      base = "licenses/";
      return getText(base + "index.json");
    }).then(function (raw) {
      var list = JSON.parse(raw);
      if (!Array.isArray(list)) list = list.licenses || list.files || [];
      list = list.map(function (x) {
        return typeof x === "string" ? { title: x.replace(/\.(txt|md)$/, ""), file: x }
          : { title: x.title || x.name || x.file, file: x.file };
      }).filter(function (x) { return x.file; });
      if (!list.length) { none(); return; }
      licencesLoaded = true;
      list.forEach(function (x) {
        fold(box, x.title, function (into) {
          var text = el("div", "licence", "Loading");
          into.appendChild(text);
          getText(base + x.file).then(function (t) { text.textContent = t; },
            function () { text.textContent = "This text could not be opened."; });
        });
      });
    }).catch(none);
  }

  /* -- panels ------------------------------------------------------------------------- */

  var panel = null;
  var scrolled = 0;
  function openPanel(id) {
    if (panel) $(panel).hidden = true;
    else scrolled = window.pageYOffset;
    panel = id;
    if (id === "history") renderHistory();
    if (id === "about") loadLicences();
    $("main").hidden = true;
    $(id).hidden = false;
    window.scrollTo(0, 0);
    $(id + "-title").focus({ preventScroll: true });
  }
  /* "leaving": another text is about to be analysed */
  function closePanel(leaving) {
    if (!panel) return false;
    var closed = panel;
    var opener = $("open-" + panel);
    $(panel).hidden = true;
    panel = null;
    $("main").hidden = false;
    grow();
    window.scrollTo(0, scrolled);
    opener.focus({ preventScroll: true });
    if (closed === "settings" && leaving !== true) schemeChanged();
    return true;
  }
  ["history", "settings", "about"].forEach(function (id) {
    $("open-" + id).addEventListener("click", function () { openPanel(id); });
    $(id).querySelector(".back").addEventListener("click", closePanel);
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closePanel(); });
  /* The app calls this for the system's back key: true when the page has used it. */
  window.sktOnBack = function () { return closePanel(); };

  /* -- start ---------------------------------------------------------------------------- */

  /* Whether letters are so large (page or system setting) that long words need less extra size. */
  function measure() {
    var probe = el("div", "probe", "x");
    document.body.appendChild(probe);
    document.documentElement.classList.toggle("huge", probe.offsetHeight > 25);    // 16 is usual
    document.body.removeChild(probe);
  }
  function resized() { measure(); grow(); }

  measure();
  renderSchemes();
  markChoices();
  var draft = store.get("draft", "");
  setText(typeof draft === "string" ? draft : "");
  window.addEventListener("resize", resized);
  if (!bridge.inApp) loadInfo();
  refreshStatus();
  // the page was reloaded, or the app was closed by the system, with a result open
  if (input.value.trim() && store.get("shown", "") === input.value) analyse(input.value, false, true);
  bridge.call("ready");
})();
