### Changed

- `uxcompose create-app` writes the page's colors by name, each with a dark one, and the lines that `set_theme` needs.
  The page follows the device; `color-scheme: light` in `input.css` keeps it light.
- `uxcompose add` names the colors that the app's own `theme.css` lacks, and no longer writes its `@import` into a
  comment that begins behind Tailwind's. If `input.css` or `theme.css` is not UTF-8, it says which one and copies nothing.
