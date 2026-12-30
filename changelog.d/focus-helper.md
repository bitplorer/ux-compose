### Added

- `focus("other-button")` puts the focus on an element after the update: `update_with(self, extra_ops=[focus("other-button")])`.
  It is for an action whose own button is gone after the update. Without it the focus is lost.
