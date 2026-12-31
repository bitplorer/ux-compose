### Changed

- `uxcompose create-app` writes the page's colors by name, each with a dark one, and the lines that `set_theme` needs.
  The page starts light; `color-scheme: light dark` in `input.css` makes it follow the device.
- `uxcompose add` names the colors that the app's own `theme.css` lacks, and no longer writes its `@import` into a
  comment that begins behind Tailwind's.
