# Code map: `codemap/`

> **Diátaxis:** explanation · **Layer:** ux-compose
> Map: [../INDEX.md](../INDEX.md). Concern→file and its "must not" stay in [ARCHITECTURE.md](../ARCHITECTURE.md).

[`codemap/`](codemap/index.json) is generated from the source: `index.json` for the
whole package, and one small file per module in `modules/`. CI fails when it is stale.

| Question | Where |
|----------|-------|
| Which module owns what? | `index.json` → `domain.owns`; one line per module in `modules/<module>.json` → `doc` |
| What is public? | `index.json` → `public_api`; `modules/<module>.json` → `public`, `symbols` with signatures |
| Who imports whom? | `modules/<module>.json` → `imports_internal`, `imported_by`; per folder `index.json` → `layer_graph` |
| Which names of ux-dom, ux-channel, ux-behavior and ux-motion do we use? | [domain.toml](domain.toml) → `depends_on` |
| Where does an HTTP or WebSocket route enter? | `index.json` → `entry_points.routes` |
| Where does a browser file enter? | This package has none of its own. `assets.py` mounts the app's folders, `htmx.py`, `live_client.py` and `hmr.py` write the script tags; the scripts themselves are in ux-dom, ux-channel and ux-motion |

## The one command

```bash
python scripts/codemap.py --write-changed
```

Run it when you change code and commit the result with the code. It needs Python only.
CI runs `python scripts/codemap.py --check`.

**A merge conflict in `docs/internals/codemap/`:** do not merge by hand. Resolve all other
files first, take either side of this folder, then run the command:

```bash
git checkout --ours docs/internals/codemap
python scripts/codemap.py --write-changed
git add docs/internals/codemap
```

## What is written by hand

| File | Content |
|------|---------|
| [domain.toml](domain.toml) | What the package owns (the concern table of ARCHITECTURE.md; a test compares them), what it does not, and each name it uses of our other libraries. A new one fails `--check` until it stands there |
| `[tool.codemap]` in [pyproject.toml](../../pyproject.toml) | One layer per module. The library does not import `ux_compose.cli` |

[`scripts/codemap.py`](../../scripts/codemap.py) is the file of ux-dom, byte for byte. Change it
there. All fields and options: ux-dom's
[CODEMAP.md](https://github.com/bitplorer/ux-dom/blob/main/docs/internals/CODEMAP.md).
