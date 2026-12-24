# Design

**Why:** agents that need a logged-in browser usually take over the user's mouse and screen. They should work in their own tab while the user keeps using the computer.

**Goals:** the user's own Dia with its logins; callable from any agent that has a shell; never moves the real cursor or raises a window; one tab per agent.

**Non-goals:** other browsers or desktop apps, true headless, uploads, hover and drag, content inside iframes.

**It has failed if:** the active tab or window changes by itself; a click lands on something other than the element asked for; a web page can send commands to the relay.

## Parts

`diactl` (Python standard library) -> relay on 127.0.0.1:9787 -> extension long-poll -> `chrome.debugger` -> tab.

- The extension only relays, answers JavaScript dialogs, and puts the user's active tab back when a page opens a new one. Page logic lives in the CLI, so the extension rarely needs a reload.
- The relay needs a random token on every request and sends no CORS headers. A command that times out is removed from the queue, so it never runs late.
- A session (`--session`, `DIACTL_SESSION`, or the agent's own session id) maps to one tab plus the tabs it opened. `use ID` borrows a user's tab; `close` only closes tabs the agent opened. In a borrowed tab the extension only steps in around a command.
- Refs remember their document, role and name. If any of them changed, the ref is stale.
- `click` refuses when another element covers the target. A guard in the page swallows the press if the layout moved at the last moment.
- Dialogs: alerts are accepted, `confirm` and `prompt` are dismissed unless `click --accept-dialog`.
- The command is not called `dia` because Dia on Windows already installs `Dia.exe` on the PATH.

## What we learned

- `tab.openerTabId` does not tell who opened a tab: Chrome sets it to the tab in front. `webNavigation.onCreatedNavigationTarget` is right.
- Checking the position before pressing is not enough. Layout shifts 7-24 ms later still hit the neighbour in 21 of 36 runs. With the in-page guard: 0 of 72.
- `debugger.onDetach` does not fire for your own detach.
- `Page.captureScreenshot` can wait forever on a still background page. Asking again works.
- Background tabs run at full speed with `Emulation.setFocusEmulationEnabled`.
