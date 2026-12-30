# ADR 0007 — The actions of one component take turns

> **Status:** accepted · **Date:** 2026-12-30 · **Layer:** ux-compose + ux-channel
> Usage: [../guides/UI.md](../guides/UI.md)

## Decision

All actions of one component, `def` and `async def`, run one after the other **for each visitor**. ux-channel owns the
lines and the waiting. ux-compose only names the component of an action (`_ux_owner` in `src/ux_compose/wire/caps.py`).

- **The key is the component object and the visitor.** The visitor is the subject of the verified Cap: the same one under
  which session state and `RefState` are stored. A guest has one of their own from the cookie. A browser without cookies
  gets a new one with each page load, and all buttons of that page carry it.
- **A call without a subject takes no turn.** It cannot write the state of a visitor, so there is nothing to protect,
  and one line for all of them would hold up strangers.
- **One line for all visitors** if the component has a field that all can change: `shared=True`, or a store of the app
  (`backend="store"`, an object, or `app.behavior.state.use(...)`). ux-compose cannot know how such a store keeps its values.
- **A click waits 10 seconds at most.** It has not started then, and its once-Cap is not spent. `ux-channel.js` sends it
  once more, so the visitor reads the refusal after about 20 seconds.
- **An action may call another one of its own component.** It runs under the same turn.

## Why

Two quick clicks ran at the same time. Both read the field, and the one that wrote last dropped the change of the other.
Every component with a list had this fault, so one place has to solve it. The lock of ux-channel before this one was per
action and for all visitors: it did not help two different actions, and it made strangers wait for each other.

## What stops one visitor from holding up others

- At most 8 calls of one visitor wait in one line. The next one is refused at once. Guests are counted by address, as for
  the rate limit.
- In a line for all visitors they take turns, one call each. A visitor with 8 waiting calls does not use up the waiting
  time of the others.
- A waiting `async` dispatch holds no worker thread.

What is left: in a line for all, a click can wait for two actions of every other visitor who waits. Such actions must be
short. A `def` action cannot be stopped once it runs: one that hangs refuses every later click of everybody until it ends.
So give each call to another service a time limit.

## Consequences

- **An app callback, such as `on_confirm`, can now run for two visitors at the same time.** The old lock kept that apart
  by accident. What they share needs its own protection.
- **It holds in one server process.** With several workers two calls can still run at the same time, also with Redis.
  Money and stock need their own check in the database.
- **The turn belongs to the component that was clicked**, not to the one that is changed. If the actions of two product
  cards both change one cart, two quick clicks can still save over each other. Let their buttons call the action of the
  component that has the state: `**bind(cart.add, sku=...)`.
- Two components that call each other at the same time wait until the limit. The log line `action_busy` names both.
- Two actions that one action starts at the same time (`asyncio.gather`) are not kept apart.
- A page load takes no turn: it only reads.

## Rejected

| Alternative | Why not |
|-------------|---------|
| Each component protects itself | The same fault in every list, and in every component an app writes |
| One lock for each component and all visitors | Strangers wait for each other |
| A lock in Redis | Every click would pay for it, and a lock with a time limit still does not make money safe |
| An option for actions beside each other | No case needs it today |
