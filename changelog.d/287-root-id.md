### Changed

- The outer tag of a component with state or actions gets `id=self.id` if the author wrote no such id. Without it an
  action ran and the page never changed, without a word.
