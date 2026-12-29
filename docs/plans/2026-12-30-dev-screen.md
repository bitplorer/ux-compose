# Error screen and readable logs under `uxcompose serve dev`

Status: prototype on `feat/dev-screen`. Nothing of this is on main.

## In two minutes

Today a mistake in the code gives a page with the words "Internal Server Error" and a hundred lines of
framework calls in the terminal. With the prototype, the page itself says what is wrong and where:

![A page whose render() fails, light](dev-screen/light.jpg)

An error in an action does not cover the page. A small badge appears at the bottom left; a click opens the same view:

![An error in an action, dark](dev-screen/dark.jpg)

- The message first, then file, line and the lines around it, all from your own code. The framework's calls are only counted.
- It goes away by itself when a save fixes the error. The page below stays open, with what was typed. Escape closes it.
- The terminal has one line for each request and each action:

```text
02:23:39  200          294 ms  GET /hello
02:23:43  ok            43 ms  lab.fine  painted #lab
02:23:44  validation     7 ms  lab.invalid  Check the form
02:23:45  error                lab.boom
    KeyError: 'coffee'
    routes/lab.py:34 in boom
        31 |     @action(caps=())
        32 |     def boom(self):
        33 |         prices = {"tea": 3}
    >   34 |         return prices["coffee"]
        35 |
        36 |     @action(caps=())
        37 |     async def later(self):
    framework calls left out (10): --log debug
```

- `--log quiet` shows errors and warnings, `--log info` (the default) also requests and actions, `--log debug` everything.
- Only this computer sees it. A visitor through `--tunnel` or from the network gets the plain page.

**Questions for the owner**

1. Is this the look and the amount of detail you want?
2. A link that opens the file in the editor: now only when serve dev was started in the terminal of VS Code. Enough for a start?
3. Badge for errors in actions, whole screen only when there is no page: right?

## What each mistake shows

Measured with a scaffolded app on Windows, main at `86895a2`. The Next.js column is from general knowledge of its
error overlay, not measured. "Yes" in the last column was seen working in the browser.

| Mistake | Today: terminal | Today: page | Next.js | Prototype |
|---|---|---|---|---|
| Syntax error on save | traceback of each worker | bar at the bottom with the message | overlay with file, line, code | Yes, the page and its text stay |
| Import error at the start | 317 lines, 10 tracebacks, serve dev ends | no connection | overlay; the server stays | Step 2: serve dev still ends |
| Exception in `render()` | about 100 lines | "Internal Server Error" | overlay | Yes |
| The same, saved while the page is open | over 3,000 lines in 45 s: the page asks ten times a second | bar "waiting for ui worker", which is wrong | overlay | Yes, 11 lines; asked once per save |
| Exception in an action | about 30 lines | toast with the raw text of the exception | overlay or badge | Yes, badge |
| `async def` action called in the wrong way | traceback | toast | overlay | Shown as "background" without an action name: step 2 |
| Exception in a background thread | not run on main | nothing | terminal | Yes, badge and terminal. An asyncio task: not seen yet |
| Refused action (Cap) | log line of the Channel | nothing useful | – | One line; not seen in the lab |
| Validation | two log lines | the message at the form | – | One line, no badge |
| `RefState` or `MorphState` used wrongly | nothing; a change in place is lost | nothing | – | From the explicit-inputs plan, as an exception or a warning |
| Unknown route | 404, twice | `{"detail":"Not Found"}` | 404 page | One line |
| Broken CSS build | Tailwind's own output | old styles | overlay | Step 3. From the code, not run: no Tailwind on this laptop |
| Channel process killed | "a worker exited", then serve dev ends | no connection | – | The same as on main (that code is not changed): step 2 |
| JavaScript error in the browser | nothing | nothing | overlay and terminal | One line in the terminal |

Noise today: each request is logged twice, and `HEAD /css/output.css` every 400 ms when there is no Tailwind.

## How it works

- A worker tells the origin process what happened, over a loopback connection that needs the session's key
  (`cli/serve_report.py`). Origin alone writes the terminal and keeps the problems, so two workers with the same
  broken code give one report, and the screen still works when the ui worker does not start.
- The page hears of it on the socket that already carried the "old code still runs" note. A page that failed is
  replaced by a small page of origin's own, with the problem inside.
- Actions come from ux-channel's after-hook: name, result, time, what was painted. Tokens are hidden with ux-channel's rule.
- Mistakes the framework itself finds stay normal exceptions and `warnings.warn`. `add_note("Fix: ...")` on an
  exception becomes the yellow box. No new function to learn, and none to import.

## Security

| Rule | How | Test in `tests/unit/test_dev_screen.py` |
|---|---|---|
| Exists only under serve dev | `serve prod` and a deployed app never import the code; no setting turns it on | `test_serve_prod_and_an_app_never_load_it` |
| Only this computer, not a tunnel | peer, Host and forwarding headers are checked | `test_nobody_else_gets_the_screen` |
| No other website reads it | Host allow-list, Origin equals Host | `test_another_website_reads_nothing` |
| Every text is text | `textContent` only; escaped attribute; strict CSP with a nonce | `test_a_page_that_fails_gets_the_screen_with_a_strict_csp` |
| No values of variables | none are collected | `test_no_value_of_a_variable` |
| No secrets, Caps, passwords, cookies | taken out of messages and source lines | `test_no_secret_and_nothing_the_request_carried` |
| No form values | what this action was sent is taken out | `test_the_form_of_the_action_is_left_out` |
| A caller cannot forge a log line | control characters are removed, length is limited | `test_a_text_of_a_caller_cannot_write_its_own_line` |
| A page cannot flood the terminal | 20 errors a minute | `test_a_page_cannot_fill_the_terminal` |
| Only our workers report | session key | `test_only_our_workers_are_heard` |
| Open in the editor starts nothing | a `vscode://` link, no route | to write in step 2 |

Known limit: the text of an exception can quote a value that came from a database. Such a value cannot be recognised,
so it is shown, on this computer only.

## Steps after the owner's yes

1. This prototype, cleaned up, with a browser test for focus, Escape, light and dark.
2. First start with broken code: origin stays up and shows it. The async case gets its action name. When the Channel
   process dies, origin starts it again and says so.
3. CSS build errors. State changes old -> new, only with `--log debug` and behind the same rules for secrets.
4. `serve prod`: a plain error page with an id that is also in the log, in the app itself, so a deployed app has it too.

Needed from ux-channel: a public name for the rule that hides signed tokens (`devtools.trace._SIGNED` today).

Accessible: the dialog is the browser's own (`showModal`), focus goes to the message, Escape closes it, the badge is a
`role="status"`, and nothing moves, so there is no motion to reduce.
