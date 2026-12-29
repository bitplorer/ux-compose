### Changed

- The outer tag of a component with state or actions gets `id=self.id` if it has no id. Without it an action ran
  and the page never changed, without a word. Still the author's work: another id on the outer tag, or a `render` that
  returns `raw(...)`, a `Fragment` or another component. An update then finds no tag with the id of the component.
