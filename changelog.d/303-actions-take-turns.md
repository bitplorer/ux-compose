- **Breaking:** the actions of one component, `def` and `async def`, run one after the other for each visitor. Two quick
  clicks no longer save over each other. Visitors no longer wait for each other, so an app callback such as `on_confirm`
  can run for two at the same time: guard what they share, such as stock, in the database. A component with a
  `shared=True` field has one line for all visitors ([ADR 0007](docs/adr/0007-actions-take-turns.md)).
- ux-channel @ `d014639`. **Breaking** where marked; more in its changelog.
  - **Breaking:** an action that succeeded answers `ok=true` also when only its page could not be updated, with the notice
    "Done, but this page could not be updated. Reload it."
  - **Breaking:** `error.retryable` is `true` only if the action has not started, and the page sends a call again by itself
    only then.
  - When the server refuses the change of a radio button, a checkbox or a select, the field goes back to what the server has.
  - After a paint the focus returns to the same field, and two rows that are clicked one right after the other are both sent.
  - New: arrow keys in menus, tabs and lists (`data-channel-keys`), and a button that copies text (`data-channel-copy`).