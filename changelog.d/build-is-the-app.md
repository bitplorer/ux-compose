- **Breaking:** `build()` returns the app, and the app is what the server loads. (#NNN)
  - `app, asgi, bundle = build(PACKAGE, ...)` is now `app = build(__file__, ...)`. The other two are `app.asgi` and `app.bundle`.
    `BuildResult` is gone.
  - The server loads `app:app`, no longer `app:asgi`. `uxcompose serve`, `build`, `deploy` and `--package` do so by default.
    A Dockerfile or a service file that names `app:asgi` needs the new name.
  - `App.boot(name, level=2)` is now `App(name, level=2)`. `App(name)` is level 1.
- **Breaking:** without `document=`, `build()` puts an HTML page around each fragment: the title, the stylesheet, the
  script of the app and a Content Security Policy, as in the `document.py` of a new app. `document=` replaces it.
  `wrap=None` sends the fragment alone.
- **Breaking:** the components of `components/` belong to the app like the pages of `routes/`. `app.add(...)` for them after
  `build()` is no longer needed. A name with `_` in front, of a file or a component, is left out.
- `build()` serves `/css` from `assets/`. `webassets.mount_css(asgi)` after it is no longer needed.
- `uxcompose create-app` writes `app.py` with one call, and neither `settings.py` nor `document.py`. With `--brand` it still
  writes `document.py`.
