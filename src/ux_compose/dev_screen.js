// The error screen of `uxcompose serve dev`. hmr.py puts it into the page before the live-reload client.
// Everything it shows is text (textContent), and its styles need no 'unsafe-inline' in the CSP.
(function () {
  if (window.__UXCOMPOSE_SCREEN__) return;

  var CSS_TEXT = [
    ":host { all: initial; color-scheme: light dark; --bg: light-dark(#fffdfa, #1c1a18); --fg: light-dark(#1c1917, #f5f3f0);",
    "  --soft: light-dark(#6b645d, #aaa39b); --line: light-dark(#e2dcd3, #3a3632); --code: light-dark(#f6f2ec, #131211);",
    "  --red: light-dark(#b3261e, #ff8a7a); --mark: light-dark(#fde7e3, #43211d); --amber: light-dark(#8a5a00, #f0c060); }",
    "* { box-sizing: border-box; }",
    "dialog { width: min(860px, calc(100vw - 32px)); max-height: calc(100vh - 48px); margin: 24px auto auto; padding: 0; overflow: auto;",
    "  border: 1px solid var(--line); border-top: 4px solid var(--red); border-radius: 10px; background: var(--bg); color: var(--fg);",
    "  font: 14px/1.5 ui-sans-serif, system-ui, sans-serif; box-shadow: 0 20px 60px #0005; }",
    "dialog::backdrop { background: #0008; }",
    "section { padding: 20px 24px; }",
    ".top { display: flex; gap: 12px; align-items: center; color: var(--soft); }",
    ".top strong { color: var(--red); } .top span:last-child { margin-left: auto; }",
    "h1 { margin: 10px 0 0; font-size: 19px; line-height: 1.35; font-weight: 650; white-space: pre-wrap; overflow-wrap: anywhere; }",
    "h1:focus { outline: none; }",
    ".note { margin: 12px 0 0; padding: 10px 12px; border-left: 3px solid var(--amber); background: var(--code); white-space: pre-wrap; }",
    ".place { margin: 16px 0 6px; font-family: ui-monospace, Consolas, monospace; font-size: 13px; overflow-wrap: anywhere; }",
    "a { color: inherit; } pre { margin: 0; padding: 10px 0; overflow: auto; border-radius: 8px; background: var(--code);",
    "  font: 13px/1.6 ui-monospace, Consolas, monospace; } pre div { padding: 0 14px; white-space: pre; min-width: max-content; }",
    "pre .bad { background: var(--mark); font-weight: 600; } pre i { font-style: normal; color: var(--soft); }",
    "details { margin-top: 16px; } summary { cursor: pointer; color: var(--soft); } details pre { margin-top: 8px; }",
    ".row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 18px; }",
    "button { font: inherit; color: var(--fg); background: var(--bg); border: 1px solid var(--line); border-radius: 7px; padding: 6px 14px; cursor: pointer; }",
    "button:hover { border-color: var(--soft); } :focus-visible { outline: 2px solid var(--red); outline-offset: 2px; }",
    ".row small { margin-left: auto; color: var(--soft); }",
    ".badge { position: fixed; z-index: 2147483647; left: 16px; bottom: 16px; display: flex; font: 13px/1.4 ui-sans-serif, system-ui, sans-serif;",
    "  max-width: calc(100vw - 32px); border-radius: 9px; box-shadow: 0 6px 24px #0004; }",
    ".badge[hidden] { display: none; } .badge button { border-color: var(--red); }",
    ".badge button:first-child { border-radius: 9px 0 0 9px; border-right: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }",
    ".badge button:last-child { border-radius: 0 9px 9px 0; padding: 6px 11px; }"
  ].join("\n");

  var KINDS = { load: "The app does not load", page: "Error in a page", action: "Error in an action", task: "Error in the background" };
  // This page itself did not come: serve dev sent these problems in its place.
  var first = document.documentElement.getAttribute("data-uxcompose-failed");
  var all = first ? JSON.parse(first) : [];
  var gone = {};        // ids that were sent away from the badge
  var small = {};       // ids that were closed: only the badge shows them
  var failed = first !== null;
  var at = 0;
  var dialog, badge, open;

  function make(tag, text, cls) {
    var el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }

  function shell() {
    if (dialog) return;
    var host = make("div");
    host.id = "uxcompose-screen";
    var root = host.attachShadow({ mode: "open" });
    var sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS_TEXT);
    root.adoptedStyleSheets = [sheet];
    dialog = make("dialog");
    dialog.setAttribute("aria-labelledby", "title");
    dialog.addEventListener("close", function () {  // Escape and the button
      seen().forEach(function (p) { small[p.id] = true; });
      show();
    });
    badge = make("div", null, "badge");
    badge.setAttribute("role", "status");
    open = make("button");
    open.type = "button";
    open.addEventListener("click", function () { at = seen().length - 1; draw(); dialog.showModal(); });
    var away = make("button", "\u00d7");
    away.type = "button";
    away.setAttribute("aria-label", "Dismiss");
    away.addEventListener("click", function () { seen().forEach(function (p) { gone[p.id] = true; }); show(); });
    badge.append(open, away);
    root.append(dialog, badge);
    document.documentElement.appendChild(host);
  }

  function seen() { return all.filter(function (p) { return !gone[p.id]; }); }

  // The whole screen only when there is nothing to work with: the app does not load, or this page did not come.
  function whole(p) {
    return !small[p.id] && (p.kind === "load" || (p.kind === "page" && failed && p.path === location.pathname));
  }

  function asText(p) {
    var lines = [p.title].concat(p.notes, p.file ? ["", p.file + ":" + p.line + (p.in ? " in " + p.in : "")] : []);
    p.code.forEach(function (row) { lines.push((row[0] === p.line ? "> " : "  ") + row[0] + " | " + row[1]); });
    return lines.join("\n");
  }

  function draw() {
    var list = seen();
    var p = list[at = Math.max(0, Math.min(at, list.length - 1))];
    var box = make("section");
    var top = make("div", null, "top");
    top.append(make("strong", KINDS[p.kind] || "Error"), make("span", p.who || p.path));
    if (list.length > 1) top.append(make("span", (at + 1) + " of " + list.length));
    var title = make("h1", p.title);
    title.id = "title";
    title.tabIndex = -1;
    title.autofocus = true;
    box.append(top, title);
    p.notes.forEach(function (note) { box.append(make("p", note, "note")); });
    if (p.file) {
      var place = make("div", null, "place");
      var where = p.file + ":" + p.line;
      if (p.edit) {
        var link = make("a", where);
        link.href = p.edit;
        link.title = "Open in the editor";
        place.append(link);
      } else place.append(where);
      if (p.in) place.append(" in " + p.in);
      box.append(place);
    }
    if (p.code.length) {
      var code = make("pre");
      code.tabIndex = 0;
      code.setAttribute("aria-label", "Source");
      p.code.forEach(function (row) {
        var line = make("div", null, row[0] === p.line ? "bad" : "");
        line.append(make("i", (row[0] === p.line ? "> " : "  ") + String(row[0]).padStart(4) + "  "), row[1]);
        code.append(line);
      });
      box.append(code);
    }
    if (p.calls.length > 1 || p.others) {
      var more = make("details");
      more.append(make("summary", "How it got there" + (p.others ? " (framework calls left out: " + p.others + ")" : "")));
      var calls = make("pre");
      p.calls.forEach(function (c) { calls.append(make("div", c[0] + ":" + c[1] + "  " + c[2])); });
      more.append(calls);
      box.append(more);
    }
    var row = make("div", null, "row");
    function button(text, run) {
      var b = make("button", text);
      b.type = "button";
      b.addEventListener("click", function () { run(b); });
      row.append(b);
    }
    button("Copy", function (b) {
      navigator.clipboard.writeText(asText(p)).then(function () { b.textContent = "Copied"; }, function () { b.textContent = "Not allowed"; });
    });
    if (list.length > 1) button("Next", function () { at = (at + 1) % list.length; draw(); });
    button("Close", function () { dialog.close(); });
    row.append(make("small", "Goes away when a save fixes it"));
    box.append(row);
    dialog.replaceChildren(box);
    if (dialog.open) title.focus();
  }

  function show() {
    var list = seen();
    if (!list.length && !dialog) return;
    shell();
    var big = list.findIndex(whole);
    if (!list.length) {
      if (dialog.open) dialog.close();
    } else if (big >= 0) {
      if (!dialog.open) { at = big; draw(); dialog.showModal(); }
      else draw();
    } else if (dialog.open) draw();
    badge.hidden = !list.length || dialog.open;
    if (list.length) open.textContent = (list.length > 1 ? list.length + " errors: " : "") + list[list.length - 1].title;
  }

  window.__UXCOMPOSE_SCREEN__ = {
    problems: function (list) { all = list; show(); },
    loadFails: function () { return all.some(function (p) { return p.kind === "load"; }); },
    pageFailed: function (yes) { failed = yes; show(); }
  };
  show();
})();
