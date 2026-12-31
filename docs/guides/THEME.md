# Light and dark: the visitor's theme

> **Diátaxis:** how-to · **Layer:** ux-compose (`ux_compose.theme`)
> Map: [../INDEX.md](../INDEX.md). Tutorial: [PATH.md](PATH.md).

| | |
|---|---|
| `set_theme("dark")` | In an action: keeps the visitor's choice for a year. The open page changes at once |
| `set_theme("")` | In an action: forgets the choice, so the page follows the device again |
| `current_theme()` | In a page or an action: the choice, or `""` |

The server writes the choice into the first HTML as `<html data-theme="dark">`. So no page
shows the wrong theme first, and it works without JavaScript. The choice stays after a reload,
a restart of the server, a sign-in and a sign-out.

## 1. Let the visitor choose

```python
from ux_compose import Component, action, bind, button, current_theme, div, set_theme, update_with


class Theme(Component):
    id = "theme"

    def render(self):
        now = current_theme()
        return div(
            *(
                button(label, aria_pressed=str(now == theme).lower(), **bind(self.choose, theme=theme))
                for theme, label in (("light", "Light"), ("dark", "Dark"), ("", "Like my device"))
            ),
            id=self.id,
        )

    @action
    def choose(self, theme: str):
        return update_with(self, extra_ops=[set_theme(theme)])
```

The names are your own: a lowercase letter, then at most 31 lowercase letters, digits and
hyphens. Any other name is a `ValueError`. For "like the device" use `""`, not a name such as
`system`.

## 2. Tell the CSS

In `assets/css/input.css`, below `@import "tailwindcss"`:

```css
@custom-variant dark {
  &:where([data-theme="dark"], [data-theme="dark"] *) {
    @slot;
  }
  @media (prefers-color-scheme: dark) {
    &:where(html:not([data-theme]), html:not([data-theme]) *) {
      @slot;
    }
  }
}

:root { color-scheme: light dark; }
:root[data-theme="light"] { color-scheme: light; }
:root[data-theme="dark"] { color-scheme: dark; }
```

An app from `create-app` has the last three lines already. In an older one the first says `light`
alone, so change it to `light dark`.

Now `dark:bg-black` counts for a visitor who chose dark, and for one who chose nothing on a
dark device. The last three lines do the same for scrollbars and form fields.

## Good to know

- **Your own `wrap=`** must return a `Document` or an `html(...)` tag. If it returns text, the
  page has no `data-theme` until a click, and in development the log says so once. Write
  `data-theme` there yourself with `current_theme()`. A page that your own route builds needs
  the same.
- **A shared cache (CDN, proxy).** Pages are `private` unless you set your own `Cache-Control`
  ([all cases](../reference/host.md#visitor-identity)). If you make a page public, the cache must
  keep the themes apart. Else a visitor with a choice gets the page of one without, or the other
  way round. An answer that asked for the theme gets `Vary: Cookie` from ux-compose. A stream that
  is not HTML must ask before its first bytes. If you make an answer public outside of the app,
  in a proxy or a CDN rule, add the header there. **Some CDNs ignore
  `Vary: Cookie`**: with those, leave the page `private`.
- **The cookie** is `uxc_theme` (`__Host-uxc_theme` over https). It holds only the name, and no
  script can read it. Anybody can change their own cookie to another name, so compare
  `current_theme()` with the names you know before you use it for more than the look.
- **It needs a click.** `set_theme` raises an error outside of an action, such as in a
  background job. Without a Channel (`level=1`) `current_theme()` is always `""`.
