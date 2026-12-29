### Added

- Every component takes `id=`, so a second one of a kind needs no subclass: `Dialog(id="delete_order", ...)`. The object that
  was added is used in the page and in `bind(delete_order.ask, ...)`. A constructor of your own passes it on:
  `super().__init__(id=id)`.
- `Content`: the type of an input that is shown, which is text, a tag or a component.

### Changed

- A subclass that sets an input of its base as a class attribute, `title = "x"`, raises `TypeError`. The constructor wrote
  over it without a word.
- `bind(x.ask)` in a page raises if `x` was not added to the app. Before, the button was dead.

### Fixed

- A tag given to a constructor, also one in a list or dict, is in every page that is painted. It was moved out of the page
  painted before, so with two paints at once a visitor could miss that piece.
