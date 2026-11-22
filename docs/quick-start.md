# Quick start, on a new machine

From a machine that has never run Catchbunny to a first scan, and out again. Each step says what you should see. The same page is in the product's documentation at `/docs/quick-start`.

## What you need

- macOS or Linux, and a terminal. The installer is tested on macOS; Linux should work the same way. Windows has not been tried.
- `curl`. Nothing else: no Python, Node or Docker. The installer fetches what Catchbunny needs. On Linux the browser also needs the system libraries a desktop already has; a minimal server or container may lack them (see [If a step fails](#if-a-step-fails)).
- For the agent steps, Claude Code or Codex on the same machine.

## Install

```bash
curl -LsSf https://raw.githubusercontent.com/cpldxx/catchbunny/main/install.sh | sh
```

It installs `uv` if you do not have it, then Catchbunny, then the browser it tests with ([what the script does](../install.sh)), and ends with "Catchbunny is installed" and the command to start it. Running it again updates Catchbunny.

Then open a new terminal: one opened before the install may not find the command. Check that it does:

```bash
catchbunny --help
```

It lists `start`, `scan` and `connect`.

## Start it

```bash
catchbunny start
```

The console opens in your browser at http://127.0.0.1:8700/app. Leave this terminal open; Ctrl+C stops it. Choose **Scan the demo shop**: a small store with bugs planted in it starts beside Catchbunny and six testers scan it. When the run ends with confirmed bugs, everything a scan needs works on this machine.

## Connect your coding agent

Leave `catchbunny start` running, and in another terminal:

```bash
catchbunny connect
```

It finds Claude Code and Codex, points each at `http://127.0.0.1:8700/mcp`, and prints one line per agent it connected. Start a new Claude Code session afterwards, or restart Codex, so it loads the tools. To check, list the servers Claude Code knows; `catchbunny` is among them, with its address:

```bash
claude mcp list
```

Without the `claude` command, for example with Claude Code only in the desktop app, Catchbunny is added to `.mcp.json` in the folder you ran `catchbunny connect` in, and only sessions in that folder see it; the line it prints says so. Run it in your project's folder, and approve the server when Claude Code asks.

Then ask the agent. The console shows the demo shop's address, usually http://127.0.0.1:8811:

> scan http://127.0.0.1:8811 with Catchbunny and show me the P1 findings

Claude Code asks before it uses a Catchbunny tool for the first time, and the scan shows in the console as it happens.

Catchbunny and the agent need to be on the same machine: on your own machine, Catchbunny answers only that machine. To share one Catchbunny between several machines, [serve it for a team](teams.md).

## Without the script

With `uv` already installed, or on a system the script does not cover:

```bash
uv tool install git+https://github.com/cpldxx/catchbunny
```

The browser is then downloaded the first time a command needs it. If uv warns that its bin folder is not on your PATH, run `uv tool update-shell` and open a new terminal; the script does that step for you.

## If a step fails

- **`catchbunny: command not found`.** Open a new terminal. Or run it by the full path the installer printed at the end.
- **Port 8700 is in use by another program.** Start it on another port, and connect agents to that one: `catchbunny start --port 8701`, then `catchbunny connect --url http://127.0.0.1:8701/mcp`.
- **The browser cannot start.** `catchbunny doctor` says why. If it was never downloaded, `catchbunny doctor --install-browser` downloads it. On Linux it may instead be missing system libraries: on Debian and Ubuntu, take the `fix:` line doctor prints and run it with `sudo` in front and `install-deps` in place of `install`.
- **No Claude Code or Codex was found on this machine.** Install the agent first, or name it: `catchbunny connect claude-code`.
- **Catchbunny is not running yet.** The agent is connected; start Catchbunny and leave it running while the agent works.
- **The agent does not see the Catchbunny tools.** Start a new session of the agent while `catchbunny start` is running.

## Remove it

Take it out of your agents, then remove the command, then what it kept. If `catchbunny connect` put it in a folder's `.mcp.json`, run the first line in that folder.

```bash
catchbunny connect --remove
```

```bash
uv tool uninstall catchbunny
```

```bash
rm -rf ~/.catchbunny
```

`~/.catchbunny` holds every run, finding and recording, so the last line deletes them for good. The test browser stays in Playwright's shared folder (`~/Library/Caches/ms-playwright` on macOS, `~/.cache/ms-playwright` on Linux), where other projects that use Playwright find it too; delete it only if nothing else needs it. `uv` and the Python it fetched stay as well; [uv's documentation](https://docs.astral.sh/uv/) explains removing them.
