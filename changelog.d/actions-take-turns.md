- **Breaking:** the actions of one component, `def` and `async def`, run one after the other for each visitor. Two quick
  clicks no longer save over each other. Visitors no longer wait for each other, so an app callback such as `on_confirm`
  can run for two at the same time: guard what they share, such as stock, in the database. A component with a
  `shared=True` field has one line for all visitors ([ADR 0007](docs/adr/0007-actions-take-turns.md)).
