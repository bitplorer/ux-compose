- **Breaking:** an `async` function given to a component whose actions and `render` are all plain `def`, such as `Login(on_signup_email=send)`,
  raises a `TypeError`. Before, it never ran, and the page said that all went well. Give a plain function, or write the
  action as `async def` and await the input.
