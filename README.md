# diactl

**Let your AI agent use the Dia browser you already have open, without fighting you for the mouse.**

[ภาษาไทย](README.th.md)

`diactl` gives Claude Code, Codex or any agent with a shell its own background tab in your [Dia](https://www.diabrowser.com). You keep browsing, working or gaming. Your mouse does not move and no window jumps to the front.

```sh
diactl open https://example.com
diactl snapshot            # - link "Learn more" [@e1]
diactl click @e1
diactl read
diactl close
```

Unofficial. Not affiliated with or endorsed by The Browser Company. Shared as is, with no promise of support; a Dia update may break it.

## Read this first

**The agent acts as you.** It can read and use every site you are logged in to in Dia: mail, shops, social accounts. The bundled skill tells agents to ask before they post, buy, delete or change settings, but that is an instruction, not a lock. Only install this if you trust the agents you run.

The extension needs Chrome's `debugger` permission, which gives full control of web pages. Dia may show a "started debugging this browser" bar while an agent works.

## Requirements

| | |
|---|---|
| Dia on Windows 11, agent in WSL | Used daily. Tested with Dia 1.12 and mirrored networking |
| Dia on Windows 11, agent on Windows | Test suite passes with Chrome for Testing 159; not yet tried with Dia itself |
| Dia on macOS | Not tested. It may work; reports are welcome |

Python 3.10 or newer. No packages to install.

## Install

```sh
git clone https://github.com/thititongumpun/dia-agent-cli
cd dia-agent-cli
python3 diactl setup       # on Windows: python diactl setup
```

Then, once, in Dia:

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and choose the folder that `setup` printed.
3. Run `diactl status`. It should say `connected to Dia`.

`setup` puts the `diactl` command in `~/.local/bin` and a skill for agents in `~/.agents/skills` and `~/.claude/skills`. Keep the cloned folder: the command runs from it.

Now ask your agent something like: *"Use diactl to open my GitHub notifications and summarise them."*

## Commands

| Command | Does |
|---|---|
| `open URL` | Open a page in your background tab |
| `snapshot` | List headings and controls with refs such as `@e3` |
| `click @e3` | Click. `--accept-dialog` says OK to a `confirm()` |
| `fill @e3 "text"` | Replace a field's text, set a date, pick an option |
| `press Enter` | Press a key, or a combination such as `Control+a` |
| `wait "text"` | Wait for text, or `--selector CSS` |
| `read [CSS]` | Print page text |
| `eval "JS"` | Run JavaScript, print JSON |
| `screenshot [FILE]` | Save a PNG |
| `tabs`, `use ID` | List tabs, work in an existing one |
| `close` | Close the tabs the agent opened, never yours |

Each agent session gets its own tab. For parallel agents, pass `--session NAME`.

Not supported: file uploads, hover and drag, content inside iframes. Dia must be open, so this is not headless.

## How it works

```
agent -> diactl -> relay on 127.0.0.1:9787 -> Dia extension -> chrome.debugger -> tab
```

- The relay listens on your computer only. Every request needs a random token made by `setup`, so a web page cannot send it commands. Any program running under your user account can read that token.
- diactl sends nothing to any server of its own and has no telemetry. What your agent reads goes to whichever AI service it uses.
- `click` refuses when the control is covered, and swallows the press if the page moves at the last moment.

More in [docs/design.md](docs/design.md).

## Update

```sh
git pull && python3 diactl setup
```

If files in `extension/` changed, press the reload arrow on "diactl bridge" in `chrome://extensions`.

## Uninstall

1. Remove "diactl bridge" in `chrome://extensions`.
2. Run `diactl stop`.
3. Delete `~/.local/bin/diactl*`, `~/.config/diactl`, `~/.local/state/diactl`, `~/.agents/skills/diactl`, `~/.claude/skills/diactl`, the `diactl-extension` folder in your home (on WSL, your Windows user folder), and the cloned folder.

## Tests

```sh
python3 -m unittest discover tests
```

They run against a separate headless Chromium, never your Dia. Install one with `npx playwright install chromium`, or set `DIACTL_TEST_CHROME` to a Chromium or Chrome for Testing binary.

## License

[MIT](LICENSE)
