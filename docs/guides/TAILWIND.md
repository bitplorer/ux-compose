# Production CSS — Tailwind

> **Diátaxis:** how-to · **Layer:** ux-compose (`ux_compose.tailwind` owns the compiler)
> Map: [../INDEX.md](../INDEX.md) · Tutorial: [PATH.md](PATH.md) §5
> Assets contract: [../../assets/README.md](../../assets/README.md)

**Job:** ship a minified stylesheet that contains only the utilities your Python
trees use, then serve that file. The browser never talks to a Tailwind CDN.

If code and this page disagree, **code wins**.

---

## Laws

1. Author utilities on the tree: `className="rounded-2xl border …"`.
2. Tokens and `@layer components` live in `assets/css/input.css`. Never CSS or
   client JS inside Python strings. Never `style(raw(CSS))`.
3. The Document **links** the generated file. It does not inline it.
4. Production compiles with `--minify`. Dev watches. Those flags are XOR.
5. `cdn.tailwindcss.com` is not the product path (`apps/pulse` is a demo).

`uxcompose create-app` stamps Tailwind `className` on Hello **and** emits
`assets/css/input.css`, a Document stylesheet link (`/css/output.css`), and
a `/css` mount from WebAssets. Compile with `uxcompose build`.

---

## Pipeline

| Step | Who | Artifact |
|------|-----|----------|
| 1. Author | you, on the tag tree | `className="…"` in `routes/*.py` |
| 2. Tokens | you, in CSS | `assets/css/input.css` |
| 3. Compile | Tailwind CLI via **uxcompose build** | `assets/static/file/css/output.css` (minified) |
| 4. Link | one Document | `link rel=stylesheet href=/css/output.css` |
| 5. Mount | FastAPI / ASGI host | `/css` → that directory |
| 6. Deploy | you, before or in the image | the minified file is on disk when uvicorn starts |

```text
className on trees
        |
        v
assets/css/input.css     <- tokens, @source / content globs
        |
        v
Tailwind CLI --minify    <- uxcompose build (ux_compose.tailwind finder + ensure)
        |
        v
assets/static/file/css/output.css
        |
        +-- Document links  /css/output.css
        +-- host mounts     /css  ->  that folder
```

`uxcompose serve dev` process-reloads `*.py`, morphs page units in the tab,
and starts a sibling Tailwind `--watch` that writes `output.css`. The
HMR client HEAD-polls `/css/output.css` and swaps the sheet. `hmr.py`
does not compile CSS. `uxcompose serve prod` and `uxcompose deploy` serve
whatever `output.css` is already on disk. Production CSS is
`uxcompose build` (minify), not a side effect of serve or deploy.

---

## 1. Author on the tree

Same classes FastAPI authors put on templates. The tree is Python.

```python
def render(self):
    return div(
        button(
            "+1",
            type="button",
            className="rounded-full bg-accent px-4 py-2 text-sm text-on-accent",
            **bind(self.inc),
        ),
        id=self.id,
        className="rounded-2xl border border-line bg-surface p-6",
    )
```

`Component.render()` stays a **fragment** (the morph payload). Do not put the
stylesheet link inside `render()`. Authors should still write fragment
`render()`; `update_with` strips a nested `#target` subtree as a safety net.

---

## 2. Tokens and scan roots

Create `assets/css/input.css`. `uxcompose create-app` already writes this
v4 CSS-first entry. Compose pins the standalone CLI at **v4.1.12**
(`ux_compose.tailwind.TAILWIND_STANDALONE_VERSION`):

```css
@import "tailwindcss";
@source "../../**/*.{py,html,js}";

/* Follows the device; "light" alone keeps it light. set_theme("dark") in an action changes it for one visitor. */
:root { color-scheme: light dark; }
:root[data-theme="light"] { color-scheme: light; }
:root[data-theme="dark"] { color-scheme: dark; }

/* light-dark(light, dark). Each name is a class: bg-surface, text-ink, border-line.
   ux-components uses the same names, and what is set here wins over its colors. */
@theme {
  --color-page: light-dark(#f3efe6, #0c0a09);
  --color-surface: light-dark(#ffffff, #1c1917);
  --color-ink: light-dark(#1c1917, #f5f5f4);
  --color-line: light-dark(#e7e5e4, #3b3532);
  --color-accent: light-dark(#292524, #e7e5e4);
  --color-on-accent: light-dark(#fafaf9, #1c1917);
  --font-display: "Fraunces", Georgia, serif;
  --font-body: "Source Sans 3", system-ui, sans-serif;
}

@layer base {
  html { background: var(--color-page); color: var(--color-ink); }
  body { margin: 0; font-family: var(--font-body); }
}

@layer components {
  /* named pieces that are not one-off utilities */
}
```

`@source` is how v4 sees `className` in Python. For a `create-app` tree, keep
the glob covering `app.py` and `routes/`.

The page follows the device. Use the names in your classes: a fixed `bg-white` stays white in the dark, and the text on
it turns light. An app that has such classes writes `color-scheme: light` in the first `:root` line, and starts light on
every device. How a visitor chooses: [THEME.md](THEME.md).

Components imported from [ux-components](https://github.com/bitplorer/ux-components)
need no line here. The package is installed at another path on each machine, so
`uxcompose build`, `build --check` and `serve dev` find it and scan it too, if a file of
the app imports `ux_components`. Components copied with `uxcompose add` are files of the
app, which the glob covers. If only another installed package imports `ux_components`,
add `import ux_components` to the app. The first import while `serve dev` runs needs a
restart; the terminal says so. Another package with classes of its own is not found.

If the package has a `theme.css` (the colors by name that its classes use), it comes along in the
same way. To change a color, set it in your own `@theme { --color-accent: ...; }`: yours always wins.
The first `uxcompose add` copies that file to `assets/css/theme.css` and adds its `@import` below
Tailwind's. From then on it is yours: no later `add` changes it, also not with `--force`. If it lacks a name, `add` says which.

A `tailwind.config.js` is optional on
v4; if you add one, scan the product files, not the library's demo globs:

```js
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app.py", "./routes/**/*.{py,html,js}"],
  theme: { extend: {} },
  plugins: [],
};
```

v3 `@tailwind base/components/utilities` still compiles. Prefer the v4 entry
above so you match the CLI compose downloads.

---

## 3. Compile for production

**Output path is fixed** by `ux_compose.tailwind.discover_css_io`
(matches `ux_compose.assets.WebAssets.static.css`):

| Role | Path |
|------|------|
| Input | `assets/css/input.css` (fallback `assets/input.css`) |
| Output | `assets/static/file/css/output.css` |

`--minify` in production. `--watch` in the `serve dev` sibling. Not both
(`argv_with_io`: minify wins, else watch).

### Product command

```bash
uxcompose build
# live CSS watch lives on serve dev — not on build
# --skip-tailwind / --skip-import for structure-only checks
```

Runs `ux_compose.tailwind` (`discover_css_io` / `resolve_tailwind` /
`argv_with_io`). Output is always `assets/static/file/css/output.css`.
create-app already emits `assets/css/input.css`.

Same argv, if you want the raw CLI (any verified `tailwindcss` binary):

```bash
tailwindcss \
  -i assets/css/input.css \
  -o assets/static/file/css/output.css \
  --minify
```

### How the CLI is found

`ux_compose.tailwind.resolve_tailwind` (first hit wins):

1. `UXCOMPOSE_TAILWIND` (not checked: your trust). Set but not a file or a
   command on PATH is an error, not a silent fall-through.
2. `tailwindcss` on PATH (not checked: your trust)
3. `pytailwindcss`'s binary for v4.1.12, only if its SHA256 matches
   (never `python -m pytailwindcss`, which downloads `latest` unverified)
4. local `node_modules/.bin` / `@tailwindcss/cli` (not checked: your trust)
5. cached official standalone under `$XDG_CACHE_HOME/ux-compose/` (v4.1.12),
   SHA256 checked on every use. A mismatch is deleted and downloaded again.
6. download that standalone (`ensure=True`; `UXCOMPOSE_TAILWIND_DOWNLOAD=0` disables)

There is no npx step. When none of these yields a CLI (downloads off, the
download failed, or a platform with no pinned digest), `uxcompose build`
fails with one error naming the platform (and, for a failed download, the
URL, the requested version and the cause). Point `UXCOMPOSE_TAILWIND` at a
`tailwindcss` binary you trust, or put one on PATH.

`uxcompose build` uses `ensure=True`. A missing CLI is a real error, not a skip.
Product compile is here.

### Verified download

`ux_compose.tailwind.TAILWIND_STANDALONE_SHA256` holds the SHA256 of each
standalone asset of v4.1.12 (linux x64/arm64 for glibc and musl, macOS
x64/arm64, windows x64), copied from the release's
[`sha256sums.txt`](https://github.com/tailwindlabs/tailwindcss/releases/download/v4.1.12/sha256sums.txt).
Windows on ARM64 gets the x64 asset (there is no windows-arm64 one; it runs under emulation).
Linux counts as musl when `platform.libc_ver()` is not glibc and this
machine's loader, `/lib/ld-musl-<arch>.so.1` (`x86_64` or `aarch64`), exists;
another arch's musl loader does not count. If detection still
picks the wrong asset on a hybrid image (the build fails with `cannot run` or the binary
exits at once), install the right `tailwindcss` and point
`UXCOMPOSE_TAILWIND=/path/to/tailwindcss` at it; step 1 wins and nothing is
downloaded.
Each build streams the download into its own temp file next to the cache
entry, hashes it, fsyncs it, and only a match is made executable and moved
into place with `os.replace`. The temp file is removed on every exit,
Ctrl-C included, and SIGTERM or SIGHUP (docker stop, systemd, `timeout`):
the download unwinds, deletes the temp file, then the process still ends
by that signal. A handler the app installed, or `nohup`'s ignore, is left
as it is. On Windows the replace fails while another build runs the
binary; a verified file already in place is then used. The installed file
is hashed again before it runs, so parallel builds on a cold cache each get
a verified binary. A mismatch deletes the file, runs
nothing, and fails the build with `TailwindIntegrityError` (expected digest,
actual digest, URL). Nothing else is tried after that.

| Variable | Effect |
|----------|--------|
| `UXCOMPOSE_TAILWIND=/path/to/tailwindcss` | use that binary (your trust, not checked) |
| `UXCOMPOSE_TAILWIND_DOWNLOAD=0` | no download; with an empty cache the build fails and says so |
| `UXCOMPOSE_TAILWIND_VERSION=vX.Y.Z` | another release; refused unless `UXCOMPOSE_TAILWIND_SHA256` is set |
| `UXCOMPOSE_TAILWIND_SHA256=<hex>` | expected digest of that release's asset for this platform |
| `UXCOMPOSE_TAILWIND_VERSION=latest` | refused |

Dev watch is the sibling process inside `uxcompose serve dev`, not a second
`uxcompose build` invocation:

```bash
uxcompose serve dev
```

Production is `uxcompose build` (minify). Not both. `TailwindStyle` on ux-dom
fails closed — do not compile from Document lifespan. The CLI is the only
compiler.

---

## 4. Link and mount

The generated file is served as **`/css/output.css`**.

Product apps mount `WebAssets.static.css` (`assets/static/file/css`) at `/css`
and link it from the Document. `href` is a string — Document does not take a
`webassets=` field.

```python
from pathlib import Path
from ux_compose import WebAssets
from ux_dom import Document
from ux_dom.dom import link, meta, title

ROOT = Path(__file__).resolve().parent
webassets = WebAssets(base_dir=ROOT / "assets", dry_run=False)

document = Document(
    head=[
        meta(charset="utf-8"),
        meta(name="viewport", content="width=device-width, initial-scale=1"),
        title("Shop"),
        link(href="/css/output.css", rel="stylesheet"),
    ],
    body=[],
    ensure_csrf_token=False,
)

# after build() / FastAPI()
webassets.mount_css(asgi)  # /css → assets/static/file/css
# document.mount(asgi) is host.bind — do not call it from app.py
```

`create-app`'s `build(document=)` attaches the Document from `document.py`
(head already has the `/css/output.css` link). `host.bind` calls
`document.mount(asgi)` (CSP + package static). `app.py` only needs
`webassets.mount_css(asgi)` for `/css`.

Atelier demos link a **static snapshot** (`/static/css/atelier.css`) until
those hosts are full product apps. Prefer `input.css` → `output.css`.

---

## 5. First paint vs morph

| Call | Must return | Why |
|------|-------------|-----|
| `Component.render()` | fragment with `id=` | morph payload; XOR with motion HTML |
| HTTP GET | Document wrapping the fragment | browser needs the stylesheet |

Proven hosts:

- **ux-dom showcase** — `page(*body)` is `Document(head=[link...])(*body)` from
  the route, not from `render()`.
- **atelier_*** — the ASGI host builds `html(head(link(...)), body(unit.render()))`.

Do **not** add `link(...)` inside `render()`. `update_with` republishes
`render()` HTML; the morph target is `#hello`, not the shell.

`uxcompose create-app` GET wraps `render()` with the author Document (host.bind `wrap=`).
The morph payload remains `render()` — never put `link(...)` inside it.

---

## 6. Deploy

Default `uxcompose deploy --provider docker` writes:

```dockerfile
FROM python:3.14 AS build
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN /opt/venv/bin/pip install --no-cache-dir -U pip \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.14-slim
WORKDIR /app
ENV PATH=/opt/venv/bin:$PATH
COPY --from=build /opt/venv /opt/venv
COPY . .
CMD ["sh", "-c", "uvicorn app:asgi --reset-contextvars --host 0.0.0.0 --port ${PORT:-8080}"]
```

No Tailwind in that image. Pick one:

### A. Compile before the image (simplest)

```bash
uxcompose build
```

Commit `output.css` (or copy it in CI). `COPY . .` ships the bytes. The
running image does not need a Tailwind binary. Fly / Render / Railway / VPS
templates from `uxcompose deploy` are the same: they start uvicorn, they do
not compile CSS. `uxcompose deploy` prints this reminder.

### B. Compile in the image

Add a build step **after** `COPY . .` so `@source` / content globs still see
`routes/*.py`:

```dockerfile
RUN uxcompose build --skip-import
```

That downloads the pinned standalone CLI and checks its SHA256 before it runs.
Do not run `--watch` in the image. Do not install Node only to compile CSS.

### C. CI artifact

Same minify command in GitHub Actions (or equivalent). Upload `output.css`.
The deploy job copies it next to the app. Image stays slim.

Leave `DEBUG` unset on the host and set `UX_CHANNEL_SECRET` either way
(`uxcompose deploy` declares it). Tailwind minify is independent of that flag. Prefer a file on disk
so workers do not race the compiler. `TailwindStyle` on ux-dom fails closed.

---

## What not to do

| Tempting | Why not |
|----------|---------|
| `script src="https://cdn.tailwindcss.com"` | Playground. Ships the compiler to every visitor. Pulse demo only. |
| `style(raw("..."))` / CSS in Python strings | Assets contract. Dual palette, no minify, CSP pain. |
| `assets/css/output.css` as the **served** file without a mount | `uxcompose build` writes `assets/static/file/css/output.css`. Link `/css/output.css` to that folder. |
| `uxcompose serve prod` as the production compiler | It serves disk CSS. Minify first with `uxcompose build`. |
| `uxcompose deploy` as a CSS build | Prepares Dockerfile / fly / render / railway / vps. Run `uxcompose build` first. |
| Compiling inside `Component.render()` | Render is the morph payload. |

---

## File map (product app after this how-to)

```text
myapp/
  settings.py                    # WebAssets
  document.py                    # Document SSoT; host wraps GET + /css/output.css link
  app.py                         # build(document=) + /css mount
  routes/hello.py                # className on the fragment; host wraps Document
  assets/css/input.css           # tokens + @source
  assets/static/file/css/
    output.css                   # minified; commit or CI/image emit
  requirements.txt
```

Verify the sheet is what the browser gets: open `/css/output.css` on the
running app. It should be minified in production (one line, utilities you
used, not the full Tailwind set).
