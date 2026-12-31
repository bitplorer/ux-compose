# Testing matrix — ux-compose

> **Diátaxis:** how-to · **Canonical:** `docs/guides/TESTING.md` · **Layer:** ux-compose  
> Map: [INDEX.md](../INDEX.md).

## Live full-featured app

**Pulse** (`apps/pulse`) is the locked product-path showcase:

- Page units under `routes/` (home, shop, lab, settings)
- `App.mount` + progressive L0–L3 (complete install; attach APIs)
- Document shell (ux-dom hard dep)
- `/api/health`, and in development `/api/doctor`

```bash
pip install -e ".[dev,serve]"

PYTHONPATH=src:. uxcompose serve dev apps.pulse.server:app --host 127.0.0.1 --port 8080
#   uxcompose serve prod apps.pulse.server:app
#   uxcompose serve dev apps.pulse.server:app --tunnel ngrok
```

Smoke:

```bash
curl -s localhost:8080/api/health
curl -s localhost:8080/api/doctor
curl -s localhost:8080/
```

Also: `apps/atelier_shop` (Makefile `shop`),
`apps/pulseboard` (Makefile `pulseboard` — SaaS command center).

---

## Test layers

| Layer | Path | What |
|-------|------|------|
| **Unit** | `tests/unit/` | tunnel parse, HMR client tag, deploy checklist, CLI help |
| **Integration** | `tests/integration/` | scaffold create-app, build(), Pulse build health |
| **Feature (CTO)** | `tests/feature/` | scaffold hello fragment, Cap mint / fail-closed, morph fragment law |
| **Regression** | `tests/regression/` | hard-cut ownership (no product CLI dual path) |
| **Concurrency** | `tests/concurrency/` | parallel dispatch |
| **Load / stress** | `tests/load/` | many sequential + threaded ops |
| **Security (pen-style)** | `tests/security/` | Isolation Law, argument sanitization, path safety |
| **Legacy** | `tests/test_*.py` | existing offline / morph / doctor suites |

---

## Commands

The full suite needs Chrome 155 or newer: on `PATH` as `google-chrome`, or on Windows and macOS where its installer puts it. `scripts/chrome_floor.py` is the version check. CI and the browser tests call it, and a major below 155 fails them. `UX_KEEP_VALUE_REQUIRE_BROWSER=1` only changes the failure message when the binary is missing. A missing browser fails the run either way. The tests do not skip.

```bash
# default (includes nested-shell fragment-law)
PYTHONPATH=src:. pytest tests/ -q

# by layer
PYTHONPATH=src:. pytest tests/unit tests/regression tests/feature -q
PYTHONPATH=src:. pytest tests/integration -q
PYTHONPATH=src:. pytest tests/concurrency tests/load -q
PYTHONPATH=src:. pytest tests/security -q

# coverage
PYTHONPATH=src:. pytest tests/ --cov=ux_compose --cov-report=term-missing -q

# markers
PYTHONPATH=src:. pytest -m "not slow" -q
PYTHONPATH=src:. pytest -m live -q   # needs fastapi / specialists
PYTHONPATH=src:. pytest -m cto_red -q --tb=short  # nested-shell fragment-law
```

Makefile:

```bash
make test
make test-matrix
make test-cto             # CTO gates (scaffold, Cap mint, fragment-law)
make test-cto-fragment-law  # nested-shell / fragment-law
make cek-repro-morph-shell  # optional sibling ../cek-auto-suite/repro_morph_shell.py
make coverage
make pulse   # live serve Pulse
```

### CTO gates (`tests/feature/`)

Automated feature suite for the product-path CTO checks. Isolation Law: no
product import of `ux_channel`. No Cap re-implementation. Product floor is
Python ≥3.14 with the pinned specialist stack.

| Gate | File | Expectation |
|------|------|-------------|
| Scaffold hello Document-path fragment (`id=hello`, no document frame) | `test_cto_scaffold_hello_fragment.py` | GREEN |
| `bind()` mints Cap when Cap Host is live; `hello.inc` Intent HTTP 401 without cap under `cek=require` (200 with the minted cap); `hello.pulse` fail-closed | `test_cto_cap_mint_fail_closed.py` | GREEN (live Intent skips without ux-channel) |
| Morph payload for `#X` must not embed outer shell/brand bar | `test_cto_fragment_law.py` | GREEN (scaffold/fragment Hello + nested-shell `cto_red`) |
| Document-path `brand_wrap`: GET brand=1, morph brand=0; no brand in `render()` | `test_cto_brand_wrap.py` | GREEN |
| GET `/` `/hello` CSS/JS presence | `test_cto_css_js_smoke.py` | GREEN source contract; ASGI GET skips without fastapi |
| FastAPI `/docs` is Document not Swagger; create-app rejects dest `site` | `test_cto_docs_site_dx.py` | GREEN (Swagger opt-in via `build(openapi=True)` / `settings.OPENAPI`) |

The nested-shell tests use an in-repo `FullShellHello` fixture that mirrors the
broken StunningCek pattern (full shell in `render()`, `update_with` targets
`#hello`). They do **not** need the stunning tree in this repo. The fixture
stays a full-shell characterization of the bad author pattern — do not rewrite
it into a fragment. Authors should still write fragment `render()`; helpers
strip the `#target` subtree as a safety net.

Optional live repro (not imported by product, not required in CI):

```bash
# clone https://github.com/bitplorer/cek-auto-suite next to ux-compose
make cek-repro-morph-shell
```

---

## Coverage policy

| Area | Target |
|------|--------|
| `cli` / `deploy` / `tunnel` / `hmr` / `serve_dev` | High (unit + integration) |
| `app` / progressive | Existing + concurrency |
| `wire/` | gated on channel install |
| Live HTTP | integration + manual / live marker |

Pen-style tests are **defensive unit checks** (sanitization, isolation), not a substitute for professional external pen-test.

---

## CI

`.github/workflows/ci.yml` installs with `uv pip install --exclude-newer`
(14 days before the run) and then runs `ci/check_dependency_cooldown.py`.
There is no override. A newer dependency waits out the 14 days, or it gets
an explicit pin in a reviewed pull request. The cutoff is CI-only. The
Makefile's local `pip install` targets are not under it.
The rule is in [CONTRIBUTING.md](../../CONTRIBUTING.md).

On a pull request, a second job runs the tests of
[ux-components](https://github.com/bitplorer/ux-components) on the branch, at the commit
that `ci.yml` names. It does not block. When tests fail, one comment on the pull request
lists them. Raise the commit in `ci.yml` after ux-components has raised its own pin.

`test_one_page_with_every_library.py` needs ux-components and
[ux-bridges](https://github.com/bitplorer/ux-bridges). CI installs both at the end, at the
commits that `ci.yml` names, and there the test fails without them. On your machine it is skipped.

## CI suggestion

```yaml
- run: pip install -e ".[dev]" pytest-cov
- run: PYTHONPATH=src:. pytest tests/ -q --cov=ux_compose --cov-fail-under=40
```

Raise `cov-fail-under` as specialists are pinned in CI.

See also: `docs/OWNERSHIP.md`, `docs/guides/CLI.md`, `docs/internals/hmr.md`,
`docs/reference/host.md`.

Clock A (payload law, path law, host bind) is locked in `tests/unit/test_host.py`.
Tests speak ASGI (`tests/asgi_http.py`) — no Starlette TestClient / httpx2.
Without `document=` the page is the Document of `build()`; `wrap=None` leaves the fragment bare.
`App.mount` passes the same `wrap=` as `build()`.
`attach_motion()` must return instances. Do not add host behaviour that is
not covered in `test_host.py`.
