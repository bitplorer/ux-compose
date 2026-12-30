### Added

- `set_theme("dark")` in an action keeps the visitor's theme for a year, and `current_theme()` reads it. The server
  writes `<html data-theme="dark">` into the first HTML, so no page shows the wrong theme first. Guide: `docs/guides/THEME.md`.
