# Critic pass — ux-compose 0.1.0

Against the mission kill criteria and Composition Laws (mental model frozen).

## Kill criteria

| Criterion | Verdict | Evidence |
|-----------|---------|----------|
| Package root is `ux-compose` | **PASS** | `src/ux_compose/`, pyproject name |
| No client runtime (React/Vue/JSX/TS) | **PASS** | Pure Python surface only |
| Hard invariants never broken | **PASS** | Isolation AST + Cap Law + XOR helpers + Document SSoT |
| Thin composition root (no re-implementation) | **PASS with residual** | Store class lives in ux-channel (`FileStateStore`). Compose `serve_state.py` is lifecycle only (ADR 0006). Residual: homemade fragment walker in `helpers.py` (`_fragment_for_target`, `_element_end`, `_open_tag_id`) as escape if ux-dom `extract_by_id` is absent (prefer owner, ux-dom#20). Isolation AST + Cap Law + XOR helpers + Document SSoT |
| Progressive L0–L3 zero-rewrite | **PASS** | Same Component class at L1 and L3; tests prove it |
| Offline path works without channel | **PASS** | Pure shim + real Behavior; offline subset green |
| Live path only through `wire/` | **PASS** | `wire/boot.py` + `wire/caps.py` + `wire/cek.py` sole importers of channel/CEK |
| Doctor teaches + fail-closed | **PASS** | IsolationViolation, incomplete-stack / fail-loud messages, dual-Document heuristic |
| Elite-love authoring surface | **PASS** | `update_with`, MorphState, @action, control, scene Plan |

## Post-ship increments (this cut)

- Unified Component: `render()` returns ux-dom tag trees; Component does **not** subclass ux-dom Component (shared MRO with tree verbs collides now or later). Tags re-exported from `ux_compose`.
- Live Cap mint path: `App.mint_cap` / `App.submit_intent` — checkout succeeds only with a real Channel Cap
- Channel FastAPI host: `Behavior.attach(asgi)` owns `Channel.boot`; never `attach(Channel)` (include_router)
- CEK door via `wire/cek.py` (`App.use_cek`) — Isolation-safe, raises when the Channel runs on another Cap service
- Product apps: `apps/atelier_shop`, `apps/atelier_studio`, `apps/nook`, `apps/pulse`
- Presence continuity cookbook: `cookbooks/PRESENCE.md`
- GitHub Actions CI: full-stack py3.14 only (specialists are hard dependencies)
- create-app scaffold emits settings.py + document.py + assets/css/input.css + progressive L1–L3 app (`build(document=)`)

## Soft notes (non-kill)

1. **Python floor is ≥3.14** — ux-dom / channel / behavior / motion are hard dependencies.
2. **Doctor dual-Document** when scanning `examples/` may still list multiple educational Document() calls — product packages construct one Document at boot (`apps/atelier_shop` and the other product apps).
3. After `use_channel`, `App.dispatch` is Host-internal (Behavior skips Caps when `_wire` is set). Live Cap verification is `submit_intent` / Channel edge. This is specialist contract, not a compose bug.
4. **Fragment walker residual** — `helpers._fragment_for_target` prefers ux-dom `extract_by_id` when importable (ux-dom#20; compose#80 C2). KEEP homemade walker as escape if absent (deleting drops fragment-law). Serialize is `to_html_bytes`. Not a second serialize. No `fragment.py`.

## Recommendation

**Ship 0.1.0** under the frozen mental model. Live Cap + Isolation-safe FastAPI attach + four product apps now exist (`apps/atelier_shop`, `atelier_studio`, `nook`, `pulse`). Do not reopen the mental model.
