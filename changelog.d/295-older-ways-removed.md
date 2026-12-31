- **Breaking:** one way to connect a button, and one way to give a component its inputs. (#295)
  - `control("cart.add", sku="oak")`, `app.control(...)` and `self.control(...)` are gone: write `**bind(self.add, sku="oak")`,
    or `**bind("cart.add", sku="oak")` outside the component. `app.control` signed for that `app`; `bind` signs for the app
    whose page or action shows the button.
  - `act("cart.add", "Add", sku="oak")` is gone: write `post_form(button("Add", type="submit", **bind(self.add, sku="oak")))`.
  - `field` and `status` are gone: write `input_(...)`, and `span(text, role="status")`.
  - `mark_dirty` is gone: keep what the page shows in a `MorphState`, or end the action with `return update_with(self)`.
  - `optional_plan`, `optional_fade` and `optional_slide` are gone: write `scene(name).enter(target, rise.enter(ms=140))`, or
    `fade` or `slide`.
  - `ux_compose.arrange` (`arrange_slots`, `wrap_in_card`, `build_heading`) and `_SEAMS` are gone: the inputs of a component
    are the parameters of its `render`.
