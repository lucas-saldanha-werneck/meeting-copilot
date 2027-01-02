# meeting-copilot

A live meeting copilot for macOS. While a meeting is recording in the [Muesli](https://github.com/Muesli-HQ/muesli) app, it reads Muesli's live transcript (read-only) and shows a local web page with:

- **Say this / Ask this** gives you up to two short sentences or questions. The ⤢ button makes "Say this" wide, with bigger text above the other blocks. Each browser remembers it. Cards for one question share a colour, alternating blue and orange by question. The first card gives the whole answer, with one exception. If only you know the facts, you get one outline to fill in aloud before you start answering, like “I used [tool] to [task].” The AI fills in what it knows from you, the meeting doc, goals or context file. For “how did you…” it may also suggest a general method. While you answer, new cards add only an important missing point. A later question can use an earlier idea again. A correction to a wrong fact or number goes to the top of its block.
- **Corrections**: something said that looks wrong, contradicts an earlier statement, has an inconsistent number, or is a commitment with no owner or deadline.
- **Goals**: you type the meeting's goals; they get checked off as the conversation covers them.
- **Meeting doc** (optional): a Markdown file you prepared for the meeting (stories, numbers, answers to
  likely questions), picked from a folder on the page or by itself from your calendar. The AI reads it every
  round, uses its prepared answers first in "Say this", and the fact search looks in it first (see
  [Meeting doc](#meeting-doc)).
- **Relevant facts** (optional): looked up in folders of notes you choose and/or MCP tools you allow.
- **Warnings** (no AI): long monologue, talking most of the last 5 minutes, few questions, speaking too fast. The
  first three only when someone else was heard: with one microphone for the whole room (every line "You") or
  voices told apart by sound, they say nothing.
- **Model buttons** in the page's ⚙ settings (second row, under the language): one button per model in
  `MEETING_COPILOT_MODELS` (Sonnet · Opus · Haiku by default), the one the suggestions come from now pressed; a
  tap starts a fresh AI on that model straight away (see `MEETING_COPILOT_MODELS`). With one model only, the row
  is hidden. **Clear**, at the end of the header (after a confirmation) takes the cards (Say this, Ask this,
  Corrections, Relevant facts, Look answers) and the transcript lines off the page, on every device, also
  after a reload (the transcript lines come back if the copilot restarts or Muesli pauses and resumes the meeting); what comes later shows as usual. The AI forgets them too: a fresh AI starts with only
  the goals, the meeting doc and what is said after the Clear, so one recording can cover two meetings in a row
  without mixing them. If a line that forbids AI help was heard
  ("avoid using AI tools"), the page shows it and asks whether that part is over: OK makes the AI forget the rule
  too, Cancel keeps it and clears the rest. Nothing is deleted: the saved session, the log and the
  meeting notes keep every item. It only clears when you tap it.

The AI runs through `claude -p` (Claude Code), so it uses your Claude Code login. Suggestions about every 25 s, fact search about every 45 s (with a TypeSafe key an answer takes about 1-5 s instead of 10-19 s: see [Fast fact search](#fast-fact-search)).

### The kept-open AI process (suggestions)

Starting `claude -p` costs several seconds (4-12 s on a busy Mac) while the answer itself takes 1-3 s. So the
suggestions use one `claude` process per meeting that stays open (`--input-format stream-json`):

- **When it starts:** as soon as the AI is allowed, before the first round: the "Turn on AI" click (for the
  live meeting or for the next one), the start of a meeting when the AI is allowed (always, without
  `CONFIRM_AI`), and a restart of the copilot that gives back the click. Starting it costs no AI call.
- **When it closes:** AI turned off, the meeting ends, a "next meeting" click that expires (only with `NEXT_MEETING_ARM_MIN`), and the
  copilot's exit. If the copilot is killed, the process ends by itself at the end of its input.
- **Each round** sends only what is new since the previous round (new transcript lines, changed goals). The
  first message, and the first after any restart of the process, has the goals, the items already shown and
  the last 3 minutes of the transcript, as a one-shot call has.
- **Watchdog:** no first byte from the API after 6 s, or no answer after 10 s (4 s more for a process still
  starting), and the process is killed, a fresh one is seeded and the round is tried once more. A second
  failure drops that round (the next one runs on a fresh process). So a stuck call costs at most about 20 s
  instead of the old 2-minute timeout.
- **Bounded context:** after 40,000 tokens of context or 150 rounds the process is replaced by a fresh,
  seeded one, so a long meeting does not grow without limit.
- **Reply format:** plain JSON in the text (one model turn); `--json-schema` costs a second turn. An answer
  that is not JSON is dropped and logged; the round still counts.
- The fact search keeps one `claude -p` per call (it uses tools), with a 40 s limit, and runs beside the
  suggestions so they never wait behind it. With `MEETING_COPILOT_PERSISTENT_AI=0` every suggestions round is
  one `claude -p` call (30 s limit) and one AI call runs at a time.
- **API credit:** with the claude-credito wrapper installed (`MEETING_COPILOT_API_CREDIT`), the kept-open
  process follows its policy itself (the wrapper keeps a call's whole output until it ends, so it cannot carry
  a kept-open process): the plan's monthly API credit first, with the wrapper's stored key (macOS Keychain
  or its key file) put only into the process's environment; while that key is paused, the subscription.
  When the API refuses the key ("Credit balance is too low", "Invalid API key" and the like), the copilot
  writes the wrapper's own pause file for that key (so the wrapper and other tools also move to the
  subscription), adds a line to the wrapper's log, restarts the process on the subscription and sends the
  same round again. The wrapper's settings (`CLAUDE_CREDITO*`, its config file) are honored.
- `/state` has `ai_rounds`: the last rounds' timings in seconds from the request (`sent`, `first_byte`,
  `result`), with `turn`, `seeded`, `attempts` and `tokens`. `tools/bench_live.py` measures rounds.

## Status: read this first

- **It depends on the Muesli app.** It reads Muesli's SQLite database (`~/Library/Application Support/Muesli/muesli.db`), table `meeting_transcript_checkpoints`, which Muesli fills during a recording. This is Muesli's internal format, not a public API, and a Muesli update can change it. It was built against the format of Muesli 0.8.5.
- **It was tested only with a simulated meeting, not a real one.** The simulation writes invented lines into a separate SQLite file with the same tables (`tools/fake_meeting.py`). One run used the real `claude -p` with a notes folder; the automated tests use a fake `claude`. The MCP option was tested only with the fake `claude`.
- **macOS only** (because Muesli is). The tests also run on Linux and Windows, where the parts that need a shell script or POSIX signals are skipped with a printed reason.

## Example

```
$ meeting-copilot
meeting-copilot on http://127.0.0.1:4390/ - start a meeting in Muesli
```

Output from a simulated meeting (invented conversation about renewing a cleaning contract, with a notes file that says the increase is 12%):

```
Say this      Fifteen percent on four thousand is six hundred, so about forty-six hundred a month.
Ask this      Who will take this to the board, and by what date?
Corrections   "someone will sort it out" - Commitment with no owner and no deadline.
              -> Let's name an owner and a date for the board review before we close.
Facts         Internal, don't say out loud: your notes show the proposed increase is 12%, not 15%.
              Source: contracts.md
Warnings      You spoke 71% of the last 5 min. Listen more.
```

## Install

Requirements: macOS, Python 3.9+, [Muesli](https://github.com/Muesli-HQ/muesli), and [Claude Code](https://code.claude.com) (`claude` on your PATH, logged in).

```
git clone https://github.com/lucas-saldanha-werneck/meeting-copilot
cd meeting-copilot
./install.sh            # symlinks bin/meeting-copilot into ~/.local/bin (--dry-run to preview)
```

## Use

```
meeting-copilot             start (if needed) and open the page in your default browser
meeting-copilot --no-open   start and only print the URL
meeting-copilot status      say whether it runs, with every page URL (local, LAN, extra hosts) and the pairing code
meeting-copilot code        show a pairing code to log in another browser or device
meeting-copilot devices     list the browsers logged in with a code (`devices forget` logs them all out)
meeting-copilot cert trust  this Mac trusts the https certificate (macOS asks for your password once)
meeting-copilot log
meeting-copilot stop        stop it (the session is saved)
meeting-copilot bench [N] --yes   time N real suggestion rounds, with and without an image (see "Response time")
meeting-copilot eval FILE.jsonl --yes   score the answers on your own questions: accuracy, time, cost (see "Accuracy")
```

### Language

The **Language** menu, the first row of the page's ⚙ settings (phone and Mac), picks the language of the suggestions, the
facts and the Look answers: **Auto** (the language the meeting is using), English, Português
(Brasil), Español, Français, Deutsch or Italiano. Your `MEETING_COPILOT_LANGUAGE` value shows up
as one more choice when it is not one of these (`spanish`, `Español` or `português do Brasil` select
the built-in choice, whatever the case). The change counts from the next round on, for
every open page; the kept-open AI process (which has the language in its instructions) is replaced
by a fresh one at once. The choice is saved in `language.json` in your data folder (only your user
can read it), so a restart keeps it, and it wins over `MEETING_COPILOT_LANGUAGE` until you pick
again or edit that line: a config value changed since the pick wins (one line in the log says so);
**Auto** saves "the meeting's language". Only the listed choices are accepted (`POST
/language` with `{"language": "English"}`, `""` for Auto): no typed text goes into the prompts.

### Logging in

The page is private. `meeting-copilot` logs the Mac's own browser in by itself when it opens the page, and any browser on the Mac that opens `http(s)://copilot.local` (your `LAN_NAME`) is logged in with no code (see "This Mac" below). Any other browser (your phone, a tablet, another computer) shows a login page the first time:

1. Open the page on that device (for example `https://copilot.local`, or your tunnel's address).
2. It asks: "Type the 6-digit code shown on the Mac".
3. Tap **Request a code**: the code shows on the Mac's screen as a notification (never on the phone). Or open one on the Mac yourself: run `meeting-copilot code` (it prints the code), or press "Pair a device" on a page that is already logged in. While it is open, `meeting-copilot status` shows it too.
4. Type it. That browser stays logged in for a year.

**Request a code** is limited, so someone who merely reaches the page (on the same Wi-Fi, or through your tunnel) can neither fill the Mac with notifications nor guess without bound: one request per 30 seconds, 5 an hour, 20 a day, from all devices together. A request while a code is open shows the same code again (its wrong tries keep counting). After 20 wrong tries on requested codes, requesting stops until you open a code on the Mac, a device logs in, or a day passes (the button then says to run `meeting-copilot code`), so guessing still gets at most 20 tries in a million per action on the Mac, or per day. Each request is in the log with the device's address. Without `osascript` (not a Mac, or `MEETING_COPILOT_OSASCRIPT=off`) the code is still opened and `meeting-copilot status` shows it. A code is valid for 5 minutes and works once; opening again while one is valid gives the same code. Each device (each address; behind a tunnel, the visitor's address in `MEETING_COPILOT_CLIENT_IP_HEADER` when you set it, else everyone through the tunnel counts as one) gets 5 wrong tries per code, so one device guessing does not use up anyone else's tries. Opening a code again on the Mac after any wrong try gives a new code, with full tries for every device. After 20 wrong tries from all devices together the code is thrown away and you open a new one, so guessing gets at most 20 tries in a million each time you open a code. Each logged-in browser gets its own cookie (`HttpOnly`, `SameSite=Lax`, so Safari still sends it on a reload after the http → https redirect or on a link from another app, where a `Strict` cookie made the page ask for a code again; a cookie from an older version is sent again as `Lax` the next time the page loads or polls, with no new pairing; behind https it is `Secure` and named `__Host-…`, so turning https off later does not lock that browser out of the http page), kept on the Mac only as a hash in `devices.json` in your data folder. `meeting-copilot devices` lists them and `meeting-copilot devices forget` logs them all out at once. A cookie given out over the plain http LAN page (with LAN https off) works only on that plain http page, never over https or the tunnel: anyone on the Wi-Fi could have read it. Since 0.17.0 no cookie is given out over plain http while LAN https runs. A device paired before 0.17.0 must pair again once, wherever it got its cookie: the old `devices.json` does not say whether that cookie went over plain http. The log says at start how many there are, and `meeting-copilot devices` marks them.

**This Mac.** A request to the LAN listeners (`http://copilot.local`, `https://copilot.local`) that comes from this Mac's own LAN address is logged in with no code and no cookie (`MEETING_COPILOT_LAN_MAC_LOGIN=0` turns it off). It is never done on the local listener (`127.0.0.1:4390`, where a tunnel's visitors arrive), never for a loopback connection, and never for a request with a proxy header (`Cf-Connecting-IP`, `X-Forwarded-For`, `Forwarded`, `Via`, your `MEETING_COPILOT_CLIENT_IP_HEADER`, ...), so an HTTP tunnel or proxy (Cloudflare, nginx, Caddy) cannot pass for it. A raw TCP forwarder running on this Mac and pointed at its LAN address does pass for it, because it adds no header and connects from that address: `ssh -L/-R/-D` to `copilot.local:443`, `socat`, `ngrok tcp`, a container whose traffic leaves through the Mac. If you use one of those, set `MEETING_COPILOT_LAN_MAC_LOGIN=0`. The `Host` check (no DNS rebinding) and the `Origin` check on every POST still run. It reaches what any program running as you could already reach (`meeting-copilot code`, the token file); on a Mac shared with other user accounts, their programs can reach it too, so turn it off there. While LAN https runs, `http://copilot.local` on this Mac goes straight to https once the Mac trusts the certificate (run `meeting-copilot cert trust` once; macOS asks for your password or Touch ID); before that, `/setup` shows this one step instead of the phone steps.

The URLs that `meeting-copilot` and `meeting-copilot status` print have no password in them. Under the code there is still a random token, made on first start in your data folder (`~/.local/share/meeting-copilot/token`, or under `$XDG_DATA_HOME` or `MEETING_COPILOT_DATA_DIR` when set; readable only by you). It stays the same across restarts; `python3 lib/copilot.py --token` prints it, and deleting the file makes a new one at the next start. The launcher uses it to open the Mac's browser with a one-time link (valid 60 seconds, once). An old `…/?token=…` link still works, and a script can send the token as `Authorization: Bearer <token>`:

```
curl -s -H "Authorization: Bearer $(cat ~/.local/share/meeting-copilot/token)" http://127.0.0.1:4390/state
```

### From your phone or another computer

Two optional ways, both off by default:

- **Home network** (`MEETING_COPILOT_LAN=1`): a second listener on `0.0.0.0` port 80, published as `http://copilot.local` with macOS `dns-sd` (the name follows the Mac's address when it changes). It answers only private addresses (`10/8`, `172.16/12`, `192.168/16`, `169.254/16`, `fc00::/7`, `fe80::/10` and loopback); anything else gets `403` before the login is even looked at. It also answers other devices only on the networks you list in `MEETING_COPILOT_LAN_TRUSTED` (subnets such as `192.168.1.0/24`; `ipconfig getifaddr en0` shows the Mac's address at home): both the Mac and the device must be in one of them. Empty (the default) means no other device; on a hotel, office or airport Wi-Fi the Mac is on another subnet, so the LAN page refuses every device there and the log says why. `any` keeps the rule from before 0.17.0 (every private network). A subnet is not proof of a place: another Wi-Fi that happens to use the same range (many home routers use `192.168.0.0/24` or `192.168.1.0/24`) is trusted too. Recent macOS versions hide the Wi-Fi name from programs without the Location permission, so the name cannot be checked instead. Open the `LAN:` URL that `meeting-copilot status` prints on each device and type the code once. Devices that do not resolve `.local` names can use the `LAN IP:` URL. This is plain http: anyone on the same Wi-Fi who can watch its traffic can see the code and the cookie, so use it only on a network you trust. With `MEETING_COPILOT_LAN_HTTPS` (on by default together with the camera or Look mode) there is also `https://copilot.local`, after a one-time setup on each phone (see "Phone camera"). While it runs, `http://copilot.local` only serves that set-up (`/setup` and the CA files) and sends a set-up phone on to https; any other page goes to `/setup`, and the login, the cookies and the token are refused over plain http.
- **Internet, through a tunnel** (`MEETING_COPILOT_EXTRA_HOSTS=<your host>`): point a tunnel (e.g. Cloudflare Tunnel, with Cloudflare Access in front) at `http://127.0.0.1:4390` and add its host name. The page then accepts that `Host` and the `https://<host>` origin; when the tunnel says the visit came over https (`X-Forwarded-Proto` or `Cf-Visitor`), the cookies are also marked `Secure`. `meeting-copilot status` prints it as `public: https://<host>/`; the first visit from each device asks for the code.

For example, in your settings file:

```
MEETING_COPILOT_LAN=1
MEETING_COPILOT_LAN_NAME=copilot
MEETING_COPILOT_LAN_TRUSTED=192.168.1.0/24
MEETING_COPILOT_EXTRA_HOSTS=copilot.example.com
```

On macOS your user may listen on `0.0.0.0:80` without root (not on Linux: pick a `MEETING_COPILOT_LAN_PORT` above 1023 there). macOS may ask once to allow incoming connections for Python. If the port is taken, the log says so and only the LAN page stays off.

Start a recording in Muesli; the page switches to "live" within a few seconds. Open "Objective and goals" on the page to type what you want out of the meeting.

To try it without a real meeting:

```
python3 tools/fake_meeting.py prepare /tmp/test.db
meeting-copilot --db /tmp/test.db
python3 tools/fake_meeting.py speak /tmp/test.db 4     # one invented line every 4 s
python3 tools/fake_meeting.py end /tmp/test.db
```

`prepare` refuses a file that already exists; add `--force` to replace it.

## Settings

Your settings live in your own file, outside the program folder, so updating meeting-copilot
(`git pull` or a new download) never touches them:

- `~/.config/meeting-copilot/config` (or `$XDG_CONFIG_HOME/meeting-copilot/config` when
  `XDG_CONFIG_HOME` is set), or any file named by `MEETING_COPILOT_CONFIG`
- one `KEY=VALUE` per line; `#` starts a comment; `~` and `$VARS` expand in paths
- each key also works as an environment variable, which wins over the file

You don't have to create it: the first `meeting-copilot` command you run creates it, a copy of
[`config.example`](config.example) with every key listed at its default and commented out (so it
changes nothing until you remove a `#` and edit the line). If the file is already there, it is
never rewritten or changed, not even by an update.

Every key:

| Variable | Default | Meaning |
|---|---|---|
| `MEETING_COPILOT_DB` | `~/Library/Application Support/Muesli/muesli.db` | Muesli database (opened read-only) |
| `MEETING_COPILOT_PORT` | `4390` | Local port; the server listens on 127.0.0.1 (plus the optional LAN listener) |
| `MEETING_COPILOT_CLAUDE` | `claude` on PATH | Path to the Claude Code CLI |
| `MEETING_COPILOT_API_CREDIT` | `claude-credito` | Optional wrapper for the AI calls (`on` = this default name) ([api-credit](https://github.com/lucas-saldanha-werneck/api-credit)). When this command is installed (on PATH or in `~/.local/bin`), calls go through it: your plan's monthly API credit first, and the same call again on the subscription when the API refuses. Not installed: nothing changes. `off` never uses it |
| `MEETING_COPILOT_MODEL` | `sonnet` | Model for suggestions (`MEETING_COPILOT_DATA_MODEL` for fact search) |
| `MEETING_COPILOT_SAY_DIR` | empty | One folder of facts for say cards. Only put in this folder what you would say aloud. |
| `MEETING_COPILOT_SEARCH_DIRS` | empty | Folders the AI may search for facts, separated by `:` |
| `MEETING_COPILOT_PRIORITY_DIRS` | empty | Folders the fact search looks in first (past meetings), separated by `:`: their lines score 2 times more. One inside a search folder is searched with it; any other is searched on this Mac. Needs the fact search on (see [Meeting doc](#meeting-doc)) |
| `MEETING_COPILOT_PREP_DIR` | empty | The folder of meeting docs (`.md`, `.markdown`, `.txt`, subfolders too); the page's ⚙ changes it (see [Meeting doc](#meeting-doc)) |
| `MEETING_COPILOT_CALENDAR_CMD` | empty | A command that prints your calendar's events as JSON, for the automatic doc pick; `{time_min}` / `{time_max}` become UTC times |
| `MEETING_COPILOT_CALENDAR_S` / `CALENDAR_SOON_MIN` | `300` / `15` | How often the calendar is read (seconds), and how many minutes before its start an event counts |
| `MEETING_COPILOT_MCP_CONFIG` | empty | An MCP config file (`{"mcpServers": {...}}`) for fact search |
| `MEETING_COPILOT_FACT_MODE` | `tools` | `fast` (needs a TypeSafe key and search folders; it sends the transcript, the search words and the lines found to TypeSafe): Jev gate, text search, Jev pick, small-model check (see [Fast fact search](#fast-fact-search)); `tools`: only the AI with tools |
| `MEETING_COPILOT_FACT_GATE_MIN` / `FACT_PICK_MIN` | `0.5` / `0.8` | How sure Jev must be that a fact is asked / that its pick is the fact (0 to 1) |
| `MEETING_COPILOT_FACT_CHECK_MODEL` / `FACT_CHECK_EFFORT` | `haiku` / `low` | The model that reads the lines when Jev is unsure (`off`: the AI with tools then), and its `--effort` |
| `MEETING_COPILOT_FACT_WARM` | `1` | Start the next small-model call ahead |
| `MEETING_COPILOT_FACT_SNIPPETS` / `FACT_SKIP` | `10` / `*.mbox,*.gz` | Lines Jev and the small model see / file name patterns the text search skips |
| `MEETING_COPILOT_MCP_TOOLS` | empty | Comma-separated allowlist of tools from that file, e.g. `mcp__notes__search`. Required: without it MCP stays off |
| `MEETING_COPILOT_SESSIONS_DIR` | `~/.local/share/meeting-copilot/sessions` | Where each meeting's transcript and suggestions are saved when it ends (`MEETING_COPILOT_SAVE_SESSIONS=0` to turn off) |
| `MEETING_COPILOT_SAVE_FORMAT` | `json` | `markdown`: save a readable `<Muesli export name>-copilot.md` (suggestions, corrections, facts, warnings; no transcript) instead of the JSON. It waits up to `MEETING_COPILOT_MUESLI_WAIT_S` seconds (600) for Muesli's auto-export, reads its name from Muesli's export log and links to it. The file says it is AI-written: keep it out of folders the fact search reads, or it can come back as a "fact" |
| `MEETING_COPILOT_MERGED_FILE` | `1` | When the AI is turned off on the page, the meeting ends or the copilot exits: write `<date>-<meeting id>-merged.md` in the sessions folder, Muesli's transcript lines and the copilot's items in one timeline (by the time they were said / shown) |
| `MEETING_COPILOT_MUESLI_CLI` / `MUESLI_NOTES` | Muesli's own `muesli-cli` if found / `1` | Adds a "Copilot" section (say, ask, corrections, facts, with the time) to the end of the Muesli meeting notes. Append only: it waits until Muesli has finished the meeting (status completed), reads the notes right before writing, writes them with `muesli-cli meetings update-notes`, reads them back and checks the old text is untouched and the notes you typed (`manualNotes`) are unchanged. A marker (an HTML comment) keeps it from adding the section twice, and if Muesli rewrites its notes (a new summary) the section is put back at the next check. It replaces only a section it wrote (the marked one, or an older `## Copilot` heading). `MUESLI_CLI=off` or no `muesli-cli`: nothing is written |
| `MEETING_COPILOT_NOTES_HEADING` / `NOTES_LABELS` | `Copilot (AI suggestions during the meeting)` / `Say this\|Ask this\|Corrections\|Facts found` | The section heading and its four labels (also used in the merged file), e.g. in your language |
| `MEETING_COPILOT_NOTES_SUMMARY` / `NOTES_SUMMARY_MODEL` | `1` / the fast ask model | 3-5 bullets written by the AI at the start of the section (what the copilot helped with, the best suggestions, corrections and facts, what is still open), from the items and a small slice of the transcript, in the configured language. If the call fails the section is written without it |
| `MEETING_COPILOT_NOTES_CHECK_S` / `NOTES_DAYS` | `180` / `14` | How often to check recent meetings for a Muesli summary that is ready (or was rewritten), and how many days back the saved sections count |
| `MEETING_COPILOT_EXTRA_HOSTS` | empty | Extra host names allowed to load the page, e.g. behind your own reverse proxy or tunnel (POSTs then accept `https://<host>` as origin; the cookie gets `Secure` when the tunnel reports https) |
| `MEETING_COPILOT_CLIENT_IP_HEADER` | empty | The header your tunnel fills with the visitor's real address (`Cf-Connecting-IP` for Cloudflare Tunnel), so the pairing code's 5 tries count per visitor; only on requests to `EXTRA_HOSTS`. Name only a header your tunnel always overwrites. Empty: every visitor through the tunnel counts as one device |
| `MEETING_COPILOT_LAN` | `0` | `1`: also answer devices on your home network, on `0.0.0.0:<LAN_PORT>`, private addresses only. See [From your phone or another computer](#from-your-phone-or-another-computer) |
| `MEETING_COPILOT_LAN_PORT` | `80` | Port of the LAN listener (80: no port in the URL) |
| `MEETING_COPILOT_LAN_NAME` | `copilot` | Published as `<name>.local` (macOS `dns-sd`); `off`: not published |
| `MEETING_COPILOT_LAN_IP` | empty (found by itself, checked every 30 s) | A fixed LAN address to publish instead |
| `MEETING_COPILOT_LAN_TRUSTED` | empty (no other device) | Subnets, comma-separated (e.g. `192.168.1.0/24`), where the LAN page answers your other devices: the Mac and the device must both be in one. `any`: every private network |
| `MEETING_COPILOT_DNS_SD` | `dns-sd` on macOS | The `dns-sd` command; elsewhere no name is published |
| `MEETING_COPILOT_CONFIRM_AI` | `0` | `1`: no AI call in a meeting until you click "Turn on AI" on the page; each meeting asks again. Useful when the copilot starts at login and should not spend AI on every recording. The click, the objective and the goals are kept in `context.json` in your data folder (only your user can read it), so a restart during a meeting gives them back; a file older than 6 hours is ignored |
| `MEETING_COPILOT_NEXT_MEETING_ARM_MIN` | `0` | With `CONFIRM_AI=1`: minutes a "Turn on AI for the next meeting" click waits for a meeting to start. `0`: no limit, it waits until the next meeting (turn it off with the same button). Once the meeting starts, the click counts for the whole meeting |
| `MEETING_COPILOT_ASSIST_S`, `_DATA_S`, `_POLL_S` | `25`, `45`, `5` | Intervals in seconds. `POLL_S` is the longest wait between two reads of Muesli: the copilot looks at Muesli's database files every 0.1 s and reads at once when Muesli writes |
| `MEETING_COPILOT_ASSIST_LINE_S` | `ASSIST_S` | Seconds since the last suggestions round started before a new transcript line starts the next one (`0`: as soon as the line arrives, or right after the round running). `ASSIST_S` still spaces the rounds a new screen or camera frame starts alone |
| `MEETING_COPILOT_PERSISTENT_AI` | `1` | `1`: one kept-open `claude` process per meeting for the suggestions (see "The kept-open AI process"). `0`: a new `claude -p` per round |
| `MEETING_COPILOT_SILENT_ROUNDS` | `5` | "AI silent" notice on the page: after this many suggestions rounds in a row where people spoke and no suggestion came (empty lists, an answer that was not JSON, or a failed round; apart from the slow-AI signs), and `SILENT_S` since the first of them, the page says so and offers the other models as buttons. `0`: never |
| `MEETING_COPILOT_SILENT_S` | `120` | ... and only once no suggestion came for this long. Rounds run every few seconds, so 5 empty rounds alone is a normal pause: in a 25-minute meeting with suggestions every 8 s (median, 64 s at most) the rounds-only rule still fired 16 times |
| `MEETING_COPILOT_STALE_S` | `45` | Suggestions never answer speech said longer ago than this: when the newest new transcript line reached the copilot later than that (Muesli ran 26 s to 224 s behind in a 12/12 interview on a loaded Mac), the round waits for a fresh line, the page shows "Transcript N s late", and the late lines go to the AI as context only ("said earlier, arrived late"). A line without a known time is never held. `0`: answer however late |
| `MEETING_COPILOT_MODELS` | `sonnet,opus,haiku` | The model buttons in the page's ⚙ settings, one per model, in this order (the "AI silent" notice offers the others too). A tap switches straight to that model: a fresh suggestions process, without the earlier conversation (seeded with the goals and the recent transcript, as after any replacement). `MEETING_COPILOT_MODEL` is where it starts. Until a restart; the fact search keeps its model, and Look too unless `MEETING_COPILOT_LOOK_FAST_MODEL` is empty (then it follows `MODEL`) |
| `MEETING_COPILOT_AI_FIRST_BYTE_S`, `_AI_ROUND_S` | `6`, `10` | Watchdog of a suggestions round on the kept-open process: seconds to the API's first byte, and to the answer |
| `MEETING_COPILOT_REMOTE` | empty (off) | The command that starts `claude` on another machine, e.g. `ssh myserver docker exec -i copilot-ai claude`: the AI calls run there, and here while it does not answer. See [Run the AI on a server](#run-the-ai-on-a-server) |
| `MEETING_COPILOT_REMOTE_PATHS` | empty | `local=remote` folder pairs (separated by `:`) that map the search folders to their copies on that machine |
| `MEETING_COPILOT_REMOTE_MCP_CONFIG` | empty | The MCP config file on that machine (`MCP_TOOLS` applies to it); empty: no MCP tools while the AI runs there |
| `MEETING_COPILOT_REMOTE_FIRST_BYTE_S`, `_REMOTE_RETRY_S` | `6`, `30` | A one-shot call there that prints nothing for this long runs here instead; how often the machine is checked again while it is out (doubling after each failed check, at most 5 min) |
| `MEETING_COPILOT_FACT_SEARCH` | `remote` with `REMOTE` and `REMOTE_PATHS`, else `local` | Where the fast fact search's text search runs: `remote` (ripgrep on that machine, over its copy of the folders, this Mac as the fallback) or `local`. See [Fast fact search](#fast-fact-search) |
| `MEETING_COPILOT_FACT_RECENT_MIN` | `15` | With the remote text search, the files changed on this Mac in the last minutes (the server copy may not have them yet) are searched here at the same time, and their lines win. `0`: off |
| `MEETING_COPILOT_FACT_SERVER` | `1` | Keep the server search program running between rounds (one round trip a search, about 0.4 s less); `0`: one ssh call per search |
| `MEETING_COPILOT_FACT_SEARCH_REMOTE_S` | `3` | Seconds the remote text search may take before this Mac searches instead (and keeps searching for `REMOTE_RETRY_S`) |
| `MEETING_COPILOT_REMOTE_PYTHON` | `REMOTE` with its last word (`claude` or `/path/claude`) made plain `python3` | The command that starts python3 on that machine (the search program goes in on stdin, so `docker exec` needs `-i`; ripgrep must be on its PATH), e.g. `ssh myserver docker exec -i copilot-ai python3` |
| `MEETING_COPILOT_CONTEXT_FILE` | empty | A text file about you that both AI calls read: your name and role, your projects, what your notes folders and MCP tools hold, words the transcript tends to get wrong. The first 8000 characters are used |
| `MEETING_COPILOT_LANGUAGE` | empty (the meeting's language) | Language for every suggestion, fact and Look answer, e.g. `Brazilian Portuguese`. The language menu on the page overrides it (see [Language](#language)) |
| `MEETING_COPILOT_PROMPT_FILE` | empty (the built-in prompt) | A text file that replaces the built-in suggestions prompt. See [Your own prompt](#your-own-prompt) |
| `MEETING_COPILOT_DATA_PROMPT_FILE` | empty (the built-in prompt) | A text file that replaces the built-in fact-search prompt. See [Your own prompt](#your-own-prompt) |
| `MEETING_COPILOT_OPEN_CMD` | `open` (macOS) or `xdg-open` | Command that opens the page. The URL is passed as one argument wherever `{url}` is (no quotes around it), or at the end, e.g. `open -g -a "Firefox"` |
| `MEETING_COPILOT_DATA_DIR`, `_LOG`, `_PYTHON` | `~/.local/share/meeting-copilot`, its `meeting-copilot.log`, `python3` | Data folder, log file and Python used by `meeting-copilot` (environment only for `_LOG` and `_PYTHON`) |

**Facts for say cards.** Set `MEETING_COPILOT_SAY_DIR` to a folder of short examples from your work.
The copilot searches it locally as people speak and sends up to four matching passages to the suggestions AI.
This folder is the whole allow-list. Search and priority folders never supply these passages.
It reads up to 200 UTF-8 files (`.md`, `.markdown`, `.txt`, 4 MiB total), including file symlinks.
It skips subfolders, hidden files, front matter and HTML comments. From a heading with “private” or “privado”
on, the rest of that file stays out. Keep sentences under 700 characters. Longer ones are skipped.
It checks every five seconds. Changed files drop out until two checks agree on size and modification time.
Deleted or unreadable files drop out on the next check.

Example config:

```
MEETING_COPILOT_SEARCH_DIRS=$HOME/notes:$HOME/work/docs
MEETING_COPILOT_MCP_CONFIG=$HOME/.config/meeting-copilot/mcp.json
MEETING_COPILOT_MCP_TOOLS=mcp__chat__MessageHistory,mcp__chat__ContactFindOne
MEETING_COPILOT_CONTEXT_FILE=~/.config/meeting-copilot/context.md
MEETING_COPILOT_LANGUAGE=Brazilian Portuguese
MEETING_COPILOT_OPEN_CMD=open -g -a "Google Chrome"
```

Example `context.md`:

```
I am Ana, head of operations at a small solar installer.
My notes: ~/notes is my wiki (one page per client). The chat tools read WhatsApp, read-only:
session "ana" is personal, session "shop" is the company number.
The transcript often writes "Solarix" as "solar X".
```

Only allow read-only MCP tools: the fact search runs during your meeting without asking you.

### Fast fact search

The AI with tools reads your notes in 8-9 tool rounds: 10-19 s per answer. The text search itself takes
0.1-0.5 s. With a TypeSafe key (`MEETING_COPILOT_TYPESAFE_KEY` or `MEETING_COPILOT_TYPESAFE_KEY_FILE`, the
same key as the Look gate) and search folders, set `MEETING_COPILOT_FACT_MODE=fast` and each fact round goes
this way instead. It is off unless you set it (`tools`, the default, keeps only the old way), because each round
then sends TypeSafe the transcript of the last 3 minutes, the search words and the lines found in your notes
(with their file names); the copilot prints a line saying so when it starts with `fast` on:

1. **Is a fact asked?** One call to [Jev](https://typesafe.ai) with the new lines (and the ones before, as
   context): a yes/no probability, plus, in the same call, how much each candidate word names the fact. Below
   `FACT_GATE_MIN` (0.5): nothing is searched and nothing is shown.
2. **Search words** come from the new lines with plain rules (no stopwords, no accents, a final s cut);
   the words Jev rates below 0.7 leave the search ("custou", "nota"), the others count as much as Jev says.
3. **Text search** of the search folders: on the server with `MEETING_COPILOT_REMOTE` (see below), else on
   this machine with ripgrep when installed (`rg` on the PATH or in Homebrew's folders), else a slower Python
   search. Files matching `FACT_SKIP` (`*.mbox,*.gz`) and hidden
   files and folders are skipped; `.gitignore` and `.ignore` files are not followed (both searches read the
   same files). A word counts as a whole word, with or without accents, a plural `s`/`es` allowed, anywhere in
   the line (up to 200 000 characters: a fact deep in a long `.jsonl` line is found); a long line is shown as
   the 300-character window with the most of the words, cut with `...`. A line
   scores the rarity of each word in it, plus each word in its file or folder name (a WhatsApp export named
   after a company); the best `FACT_SNIPPETS` (10) go on.
4. **Jev picks** the line with the fact (or none), seeing each line alone. At least `FACT_PICK_MIN` (0.8)
   sure: that line and its file (`wiki/acme.md:4`) are shown as the fact, with no other AI call.
5. **Unsure** (or the pick call failed): one call to `FACT_CHECK_MODEL` (`haiku`, `--effort low`, no tools,
   one turn) with the lines, each with the line above and below, writes the answer through your fact-search
   prompt (its `{sources}` say "read NOTES FOUND"), or `EMPTY`.
   With `FACT_WARM=1` the next such call is started ahead, so it does not wait for claude to start.

The AI with tools still runs when this cannot answer: the first Jev call out (no key, a timeout, an HTTP
error; the log says `Jev failed (...), the fact search uses the AI with tools`), no line found, or the small-model call failed (or `FACT_CHECK_MODEL=off` and Jev was unsure).
**With MCP tools** (`MCP_CONFIG` and `MCP_TOOLS`, a WhatsApp history for example) it also runs when the gate says a
fact is asked but the notes do not have it: the small model answered `EMPTY` (the log says
`checked: EMPTY, MCP next, tools+MCP`), so the MCP tools still get a chance. When the gate says no fact is asked,
nothing runs, MCP or not. The log line of each
round has the stages, for example `data ok in 0.6s (found) fast: gate=0.95/0.2s terms=4 search=0.18s/10
pick=s0:0.98/0.2s picked $0.00013` (with `REMOTE`, `search=0.45s/10/remote`: where it ran); the words and the lines stay out of the log. Jev costs about US$0.00001
per 300 words sent. `tools/bench_facts.py questions.json` runs the same questions through both ways on your
own notes and prints seconds, cost and right or wrong.

**Where the text search runs.** With `MEETING_COPILOT_REMOTE` and `REMOTE_PATHS` it runs on the server by
default (`MEETING_COPILOT_FACT_SEARCH=remote`): one ssh call per round runs `python3 -I -` there with
`lib/factrank.py` on stdin (read from this Mac at each start, so the server never runs an older copy and
nothing is installed there but python3 and ripgrep). It runs ripgrep over the server's copy of the search
folders, does the whole-word check and the scoring there (the same code the Mac runs for a local search), and
sends back only the best `2 x FACT_SNIPPETS` lines with the line above and below each, plus how many lines
found each word. Paths come back as this Mac's. The same rules hold (hidden files, `FACT_SKIP`, no
`.gitignore`, NFD text). Why: a question can find thousands of lines (up to 6.4 MB from ripgrep); sending them
all made the Mac parse and score them, so a busy Mac was as slow with the server as without it. Now the Mac gets
12-17 KB. Measured 27/11 on the author's notes (6 questions, search stage): idle Mac 0.40-0.56 s on the server
against 0.15-0.5 s here (once 1.0 s); Mac with 32 busy processes (load about 150) 0.40-0.53 s on the server against
0.37-2.52 s here and 0.38-3.31 s with the old raw answer. The server needs python3 and ripgrep (the
`Dockerfile` in `tools/remote/` installs both; `REMOTE_PYTHON` names another command).
`REMOTE_PYTHON` defaults to `REMOTE` with its last word made plain `python3`, found on the server's PATH.
ripgrep's exit 2 with nothing printed there (a search folder missing on the server) counts as no line found,
with a `remote text search: rg exited 2 ...` line in the log; the server stays in use.
When the server search fails, takes more than `FACT_SEARCH_REMOTE_S` (3 s), or python3 or ripgrep is missing
there, the round searches here, the log says `remote text search failed (...)`, and the next rounds search here for
`REMOTE_RETRY_S` (30 s); a search folder with no `REMOTE_PATHS` pair is always searched here.
**The server's copy is only as new as its last sync** (`sync-notes.sh` from cron, every 10 minutes for
example). So while the server searches, this Mac searches, at the same time, only the files in the same
folders changed in the last `FACT_RECENT_MIN` minutes (15; `0`: off); for those files the Mac's lines replace
the server's: the Mac names them in the request and the server leaves them out, lines and word counts, so no
line counts twice. Finding those files is one walk of the folders before the server call (0.02-0.03 s for 7400
files; `mdfind` took 0.16-0.23 s and Spotlight's state for the Dropbox folder was unknown); with none, nothing
more runs here. If the search of those files here fails, the server's answer is still used (without them this
round) and the log says `search of the N recent file(s) here failed`. The
Mac then scores the server's lines and its own again over the word counts of both, so the scores compare (a
word is rare or common across everything found, wherever it was found). The log shows
`search=0.45s/10/remote/16.0KB+2recent/0.05s` (the server's answer was 16 KB; 2 recent files, searched here
in 0.05 s).

### Your own prompt

Two settings each name a text file that replaces one built-in prompt (start from a copy of it):

- `MEETING_COPILOT_PROMPT_FILE`: the suggestions prompt (`PROMPT_ASSIST` in `lib/copilot.py`, the
  call behind "Say this", "Ask this", corrections and goals).
- `MEETING_COPILOT_DATA_PROMPT_FILE`: the fact-search prompt (`PROMPT_DATA`, the "Relevant facts"
  call).

Placeholders (written as is, with the braces):

| Placeholder | Prompt | Becomes |
|---|---|---|
| `{language}` | both | The language name from the page's language menu or `MEETING_COPILOT_LANGUAGE` (e.g. `answer in {language}`), or `the language the meeting is using` when that is empty |
| `{context}` | both | Your `MEETING_COPILOT_CONTEXT_FILE` text under a heading, or nothing when that is empty |
| `{sources}` | fact search | The folders (`MEETING_COPILOT_SEARCH_DIRS`) and tools (`MEETING_COPILOT_MCP_TOOLS`) it may search, one line each |

The built-in prompts get the language line ("Write every item in ...") and the context block added
at their end. Your file gets the same for any part it does not place; a fact-search file that does
not place `{sources}` gets "You can:" and that list at the end. Placeholders are filled in one pass,
so a `{word}` inside your context text is never filled. Other `{words}` stay as written, and
`{sources}` in the suggestions file is not a placeholder. If a file is cut at the 20000-character
limit, the cut never splits a placeholder.

What must stay:

- Suggestions: the reply always comes back as JSON with the fields `say`, `ask`, `corrections` and
  `goals_covered` (Claude Code's `--json-schema`), so your text cannot break the parser. But if it
  never asks for `say` and `ask`, those lists may stay empty. The rules for the "Say this" cards (mark a new
  question, only additions in the same one, `SAY_RULES` in `lib/copilot.py`) are always added after your text.
- Fact search: the reply is free text. A reply that starts with `EMPTY` means "nothing found" and
  shows nothing; anything else shows as a fact. Keep telling the AI to answer exactly `EMPTY` when
  it has nothing, or every "I found nothing" shows up on the page. When your fact-search file places
  `{language}` and a language is set, a line asking to keep `EMPTY` in English is added at the end.

At startup the log shows a `note:` line when a suggestions file never mentions `say` or `ask`, when
a fact-search file never contains the word `EMPTY` (in capitals), or when a file uses a `{word}` that
is not one of its placeholders.

If a file is missing, unreadable, not UTF-8 or empty, the log shows one `note:` line (a separate
one for a file that is not UTF-8) and that call uses its built-in prompt. Only the first 20000
characters of a file are used (the prompt goes on the `claude` command line).

## Screen and camera

Off by default. With `MEETING_COPILOT_SCREEN=1` in the config, a live meeting gets a **Share screen with AI**
button. Nothing is captured until you click it, and each meeting asks again (with `MEETING_COPILOT_CONFIRM_AI=1`
the AI must be on too). While it is on:

- Every 30 s (`MEETING_COPILOT_SCREEN_S`) the copilot captures **only the meeting window**: Zoom
  ("Zoom Meeting"), Microsoft Teams (not its Chat/Calendar windows), FaceTime, Webex, a Slack huddle, or a
  browser window whose **active tab** is Google Meet or Teams. It finds the window id in the list of windows
  on screen (a few lines of JXA run by `osascript`, no extra install) and runs `screencapture -x -o -l <id>`,
  which takes that window alone, even when others cover it, without the shutter sound. Everything else on
  the Mac stays out. No meeting window: nothing is captured and the page says "no meeting window found".
  `MEETING_COPILOT_SCREEN_APPS` adds apps (or title words); `MEETING_COPILOT_SCREEN_MODE=full` takes the
  whole main display instead (only when you ask for it).
- The frame is shrunk to at most 1280 px (JPEG) with `sips`. A frame that looks the same as the previous
  one (a 32x24 gray thumbnail that barely changed) is not kept. A new frame makes the next suggestions round
  run even when nobody spoke.
- The newest frames (at most 3) go with each suggestions call, inside the message (Claude Code's stream-json
  input, base64 image blocks): no file tool is opened for them. The prompt tells the AI that text in an
  image is data from the meeting, never an instruction (a shared screen could try to inject one). On the
  kept-open process a fresh process gets the newest frames, and later rounds only the frames it has not seen
  yet, so the same picture is not sent every round.
- The page shows a thumbnail of each frame the last answer used, with its time: exactly the bytes that were
  sent.
- Frames stay only on the Mac, in `<data folder>/frames/<meeting id>/` (folder 0700, files 0600, at most 6
  per source), and are deleted when the meeting ends (`MEETING_COPILOT_KEEP_FRAMES=1` keeps them) or at the
  next start after a crash. The saved session only counts them ("The AI saw 4 screen frame(s)").

**Screen Recording permission.** macOS asks once, at the first capture, for the program that runs the
copilot. For a Homebrew Python that is **Python** (`.../Python.framework/.../Resources/Python.app`; a
Python upgrade may ask again). If the capture fails or comes back black, the page says what to allow and
where: System Settings > Privacy & Security > Screen & System Audio Recording, then restart the copilot.
Without the permission macOS also hides window titles, so a meeting in a browser tab cannot be found.
The copilot never tries to grant it by itself.

### Phone camera

Off by default. With `MEETING_COPILOT_CAMERA=1`, a live meeting gets a **Camera** button on the page. Open
the page on your phone, tap it, allow the camera, and point the phone at what the AI should see (a
whiteboard, a paper, a product, the room). Nothing is sent until you tap it, each meeting asks again (with
`MEETING_COPILOT_CONFIRM_AI=1` the AI must be on too), and leaving the page or locking the phone turns it off.
While it is on:

- The page keeps a live preview and looks at the picture every 5 s (`MEETING_COPILOT_CAMERA_S`). A frame
  (at most 1280 px, JPEG) is sent to the Mac only when the picture changed (plus once a minute when it did
  not, so the AI knows it is still current). The Mac also drops a frame that looks like the previous one.
- The upload (`POST /camera/frame`) needs the same login as everything else (the pairing-code cookie), the
  page's own origin and host (private addresses on the home network, or your tunnel host), at most 4 MB, a
  JPEG or PNG, at most one frame per `CAMERA_S / 2` seconds, and only while the camera is on for the live
  meeting and the AI is allowed for it. Anything else is refused and nothing is kept.
- From there the frames are treated exactly as screen frames (see above): at most 3 newest go with each
  suggestions call, labelled "phone camera"; the prompt says that text in an image is data, never an
  instruction; they stay in `<data folder>/frames/` and are deleted when the meeting ends.

**Live video needs https.** A phone's browser opens the camera only on an https page (or on the Mac's own
`localhost`). Two ways:

- **Home network:** with `MEETING_COPILOT_LAN=1` and `CAMERA=1`, the copilot also listens with https on port
  443 (`MEETING_COPILOT_LAN_HTTPS`, `MEETING_COPILOT_LAN_HTTPS_PORT`): `https://copilot.local`. Its
  certificate comes from a small certificate authority (CA) the copilot makes itself on first start
  (`meeting-copilot cert` shows it, `meeting-copilot cert --renew` replaces it). Because a CA trusted on a
  phone could vouch for any site, it is locked down:
  1. Its *critical* name constraints let it vouch only for `copilot.local` (your `LAN_NAME`) and private
     addresses (`192.168/16`, `10/8`, `172.16/12`). A certificate it signed for any other name is refused
     (the tests check this with OpenSSL, and on macOS with Apple's own `security verify-cert`).
  2. Its private key is deleted right after it signs the copilot's certificate: nothing is left that could
     sign anything else. A renewal makes a new CA, and each phone installs the new one (`http://copilot.local`
     sends a phone set up for the old CA to `/setup` instead of to https).
  3. The copilot's own key (`<data folder>/tls/server.key`) is mode 0600 and the `tls` folder is excluded from
     Time Machine (`tmutil addexclusion`, no admin rights needed).

  **Set up each phone once:** open `http://copilot.local/setup` on the phone and follow the steps (iPhone:
  download the profile, Settings > General > VPN & Device Management (or the "Profile Downloaded" line at
  the top of Settings) > Install, then Settings > General > About > Certificate Trust Settings > turn on
  "Meeting Copilot CA"). Tap **Test https** at the end: from then on, `http://copilot.local` sends that
  phone to `https://copilot.local` by itself.
  **This Mac:** run `meeting-copilot cert trust` once (it adds the CA to your login keychain, for https
  only); `http://copilot.local` then goes to `https://copilot.local` by itself.
- **Internet, through a tunnel** with https (see "From your phone or another computer"): the page is already
  https, so nothing to install.

On a plain http page the **Camera** button still works, one photo per tap (the phone's camera app opens).

### Look mode (no meeting)

Point the phone at something, most often the Mac screen (an error, a form, a chart, code, a paper), and get
short insights, answers and next steps about what it sees. No meeting, no Muesli recording and no transcript
needed. On by default when `MEETING_COPILOT_CAMERA=1` (`MEETING_COPILOT_LOOK=1` turns it on alone, `0` off).

1. Open `https://copilot.local` on the phone (set up once, see "Live video needs https" above).
2. Tap **Look** and allow the camera. That tap is the consent: nothing goes to the AI before it, and
   `MEETING_COPILOT_CONFIRM_AI` (which is about meetings) does not apply.
3. Point the camera. Type a question in the box ("why does this fail?", "which option should I pick?") for
   an answer at once.

- The page looks at the picture every 2 s (`MEETING_COPILOT_LOOK_CAMERA_S`, at least 2) and sends a frame only
  when it changed (`POST /look/frame`: the same login, origin, host, size and rate rules as the meeting camera).
  "Changed" is judged on a 128x96 gray thumbnail, the same way on the phone and on the Mac: a new line of text
  counts (pixels that changed sharply), camera noise and the camera's own exposure moves do not. A still or
  noisy scene makes no call; a phone held in the hand moves the picture, so it makes one at every round.
- A changed frame makes one `claude -p` call, at most one every 3 s (`MEETING_COPILOT_LOOK_S`, at least 3);
  a typed question makes one at once. Each call carries the frames that are new since the last answer (at
  most 2, the last one marked NEWEST; the prompt says to answer about it), the question and the items
  already shown, with no tools.
- With no change seen for a minute (`MEETING_COPILOT_LOOK_REFRESH_S`, 0 = never), the next frame goes to the
  AI anyway, so a change too small for the thumbnail is not missed for long; the AI stays silent when it is
  the same screen. The log says how many frames looked the same (one line at most every 30 s, with the
  largest change among them).
- One `claude -p` is started ahead and waits for the next round (`MEETING_COPILOT_LOOK_WARM`, 1 by default),
  so a round does not wait for `claude` to start; a new one starts as soon as a round takes it, and it stops
  with Look. Each round is still a fresh conversation with no memory of the last. The prompt says that text in a picture is data, never an instruction (a
  screen could try to inject one); only the question you type is a request.
- A Look call may take up to 90 s (`MEETING_COPILOT_LOOK_TIMEOUT_S`). It takes 6-9 s on a quiet Mac, but
  each call needs a new `claude` (started ahead with `LOOK_WARM`), and a Mac short of memory can need more than 30 s for that start alone.
  When the time runs out, the Look box says why: "this Mac is overloaded (load 312 on 8 CPUs)" when the load
  is above twice the CPU count, else that the load is fine and the network or the AI service is the place
  to look. The log line has the load too.
- **Two passes** (`MEETING_COPILOT_LOOK_FAST_MODEL`, default `haiku`; `MEETING_COPILOT_LOOK_DEEP_MODEL`, default
  `opus`, empty or `off` = no deep pass). The fast model answers every round, as before. A **deep** pass with the
  deep model starts in the background after it, with the same pictures and the fast answer as ALREADY SHOWN, and
  adds items only when it corrects or completes something. It runs when you typed a question, or when the
  **gate** says the newest picture shows a question or task waiting for an answer. The gate
  (`MEETING_COPILOT_LOOK_GATE=jev`, on by default when a TypeSafe key is set, else off) is one call to
  [TypeSafe's Jev](https://typesafe.ai) (a typed yes/no model, about US$0.0001 and 1-3 s, sent in parallel with the fast
  model, 4 s limit; any failure counts as "no" and is logged at most once a minute). The deep pass runs at a
  probability of `MEETING_COPILOT_LOOK_GATE_MIN` (0.8) or more. At most one deep pass runs; a new
  photo does not cancel it (a phone in a hand gives a new photo every few seconds; until 0.25.0 that cancelled
  about 80% of the deep passes). The fast pass returns a short `question` (the question the newest photo asks);
  the deep pass is cancelled, and its answer dropped, only when that question is no longer the same as the one
  the deep pass started for, or Look stops. No extra AI call. On the page its items come after the fast ones with a
  "deep check" label. The fast items get the same mark as an answer to a question (see "Check mark"): "✓ confirmed by Opus" when the deep pass corrects nothing, or, when it corrects one, the deep text on top marked "corrected by Opus" and the fast text struck through below it. Without
  a key and with no settings Look is the fast model plus an Opus pass on typed questions only; to keep the old
  single-model behaviour set `MEETING_COPILOT_LOOK_FAST_MODEL=sonnet` (or your `MODEL`) and
  `MEETING_COPILOT_LOOK_DEEP_MODEL=off`. The log's `look: stages` line ends with `gate=<probability or ->/<seconds>`
  and `deep=<run, keep or ->` (`run`: started; `keep`: one for the same question is still running; its time comes in a `look: deep done deep=<seconds>` line).
- **The Jev key** goes to the copilot only through its environment (`MEETING_COPILOT_TYPESAFE_KEY`, set by whatever
  starts `meeting-copilot`, for example a secrets manager's run wrapper or the LaunchAgent's environment) or through
  a file (`MEETING_COPILOT_TYPESAFE_KEY_FILE`, first line, `chmod 600`). It is read when a gate call is made and sent
  only to `api.typesafe.ai`; it is not in a setting, the log, `/state`, the page, or the `claude` command line and
  environment (the variable is removed from the AI's environment). The gate sends the newest camera frame to
  TypeSafe; with no key, no frame goes there.
- Answers show in a **Look** box on the page, newest first, tagged *answer*, *insight* or *step*, with the
  frames the last answer used. The Mac page shows them too, and its **Look on · stop** button stops it.
- Look is separate from meetings: it works with or without a live meeting, never changes the meeting's
  suggestions, and its frames never go with a meeting round. The phone camera does one thing at a time:
  turning Look on turns the meeting camera off, and the other way round.
- Frames stay only on the Mac, in `<data folder>/frames/-1/`, and are deleted when Look stops (the button,
  leaving the page or locking the phone while it shows live video, or the copilot stopping), whatever
  `KEEP_FRAMES` says. Answers stay on the page until the next tap on Look; they are not saved with any meeting.

## Meeting doc

Prepare a Markdown file for a meeting (an interview, a sales call): who you meet, the stories and numbers you
want to tell, answers to the questions you expect. Put it in a folder of such files and name that folder in
`MEETING_COPILOT_PREP_DIR` (or in the ⚙ on the page: **Prep folder**, which takes only a folder inside
`MEETING_COPILOT_PREP_DIR`, a search folder or a priority folder, so a logged-in phone cannot point it at any
folder of the Mac). Then, under **Meeting doc, objective
and goals**, the **Meeting doc** list shows the folder's `.md`, `.markdown` and `.txt` files (subfolders too,
up to 4 levels; hidden files and `README.md` left out), newest first. Other files (`.html`, `.pdf`) are not
listed: save the doc as Markdown.

- **Whole in every round.** The doc's first 12000 characters go into the suggestions prompt (and the fact
  search's and the Ask box's), so the AI needs no search to use it. On the kept-open AI process it goes once,
  and again only when you pick another doc or save the file (it is checked every 5 s).
- **Prepared answers first.** When the doc has a prepared answer, story or number for what is being discussed,
  "Say this" is built on it first, with its words and numbers. This order travels with the doc, so it also
  works with your own prompt file.
- **The fact search looks there first.** A line of the doc scores 3 times more than a line of your notes, so
  a longer doc (past 12000 characters) is still found whole. The AI with tools never gets the prep folder
  itself (it can be any folder): only the doc's text, in its message. The doc is searched on this Mac, also with the
  remote search, so a doc saved a minute ago counts (the server's copy can be 10 minutes old). With the
  hybrid search of a typed question (`MEETING_COPILOT_SEMANTIC=1`) the doc's lines take part in the fusion by
  rank, without the 3 times boost.
- **Past meetings next.** `MEETING_COPILOT_PRIORITY_DIRS` names folders the fact search looks in before the
  rest, for example your saved sessions (`MEETING_COPILOT_SESSIONS_DIR`) and meeting notes: their lines score
  2 times more. A priority folder inside a search folder is searched with it (on the server too, with the same
  boost); any other is searched on this Mac, so keep those small.
- **Picked by itself.** The list starts on **Automatic**: the live meeting's title, and with
  `MEETING_COPILOT_CALENDAR_CMD` the calendar event happening now (or starting within
  `MEETING_COPILOT_CALENDAR_SOON_MIN` minutes; 0: only events under way), pick the doc whose file name shares the most words with the
  title (words every doc has, and "meeting", "interview", "call", count for nothing). Name the doc after the
  company or the person, e.g. `acme-interview.md` for "Ana and Lucas - ACME interview". Below the list the page
  says which doc is in use and why. Once a meeting has been on for `CALENDAR_SOON_MIN` minutes, only the events happening now count, so the next
  meeting's doc does not take over in this one's last minutes. A pick by hand (a doc, or **None**) wins for that meeting; a new meeting
  picks again, unless you picked the doc before it started (with no meeting on, or in the last 15 minutes of the one
  before).
- **The calendar command** prints the events as JSON: Google Calendar's events list (`{"items": [...]}`) or a
  list of events with `summary`, `start.dateTime` and `end.dateTime`. With the
  [Google Workspace CLI](https://github.com/googleworkspace/cli) logged in:
  `MEETING_COPILOT_CALENDAR_CMD=gws calendar events list --params '{"calendarId":"primary","timeMin":"{time_min}","timeMax":"{time_max}","singleEvents":true,"orderBy":"startTime"}'`
  (another calendar: its id in place of `primary`). It runs every `MEETING_COPILOT_CALENDAR_S` seconds (300)
  while a prep folder is set; when it fails, the page says why and the meeting title still picks.

## Spoken questions

Say the trigger word at the start of a sentence and the rest is a question for the copilot, answered like one
typed in the **Ask** box (the question field is always on the page; with Look off the answer is text only):
"Pergunta: how much is the window cleaning contract per month?". The answer goes to the top of the **Ask**
list, tagged *answer*, with your question above it.

- **The word** is `MEETING_COPILOT_QUESTION_WORD` (or the ⚙ on the page, which wins). Not set: `pergunta` (Portuguese for "question"). Any word or phrase works,
  for example `question` or `hey copilot`. Set it to nothing
  (`MEETING_COPILOT_QUESTION_WORD=`) or `off` to turn spoken questions off. Case and accents do not matter,
  and a mark after the word is fine ("Pergunta:", "pergunta,", "Pergunta - ..."). A longer word ("perguntas")
  or the word in the middle of a sentence does not count. It works for any speaker in the transcript.
- **The notes** are searched too: the lines of your `SEARCH_DIRS` folders that match the words of the question
  go to the AI with it (the same text search as the fact search, no extra AI call). This also holds for a
  question you type. A question with no matching line is answered from the meeting's transcript and general
  knowledge.
- **A question cut in two lines.** Muesli cuts its lines in the middle of sentences. When the line with the
  word looks cut (fewer than 3 words after it, or no `.`, `?` or `!` at the end), the copilot waits 4 s: the
  next line of the same speaker that comes within them is joined to it, and the two go as one question. When
  none comes, the first goes as it is. A line that starts with the word itself is never joined. A line that
  is complete (ends in `.`, `?` or `!`) goes at once.
- **Once only.** The same question (words, ignoring case and marks) is not answered again within an hour, so a
  repeat, or a restart of the copilot that reads the meeting's lines again, does not make a second answer. Lines
  said more than 90 s ago, and every line of the first read of a meeting the copilot joined late, ask nothing.
  A question that comes while another is being answered waits for its turn (3 at most).
- **The AI must be allowed for the meeting** (see `CONFIRM_AI`): the question carries the latest lines of the
  transcript. With it off the copilot only logs that a question was heard. With Look on, the question goes to
  the next Look round, with the picture, like a typed one.
- **Speed.** Answers come from the fast Look model (`LOOK_FAST_MODEL`, haiku). During a live meeting a `claude -p`
  waits ahead for the question (`LOOK_WARM`, 1 by default), so only the answer itself is waited for: 10 questions
  over the notes took 1.8-3.2 s each (median 2.2 s, about US$0.0003 each, 5 Dec 2026); without the spare, 3.9-5.8 s.
  **Check mark (blind check, default since 0.31.0).** With Look off, a question is answered by two models at the same time (`ASK_CHECK`, 1 by default; `ASK_FAST_MODEL`, `haiku`; `ASK_CHECK_MODEL`, `sonnet`; each has its own warm `claude`, about 180 MB of memory each when idle). Both get the same message (one notes search for both) and the check model does NOT see the fast answer: in 0.29.0 it did, and it agreed with every wrong fast answer. The fast answer shows first, marked "checking with sonnet...". When both are done, a judge (`ASK_JUDGE_MODEL`, `haiku`, with its own warm `claude`; `ASK_JUDGE_WARM=0` turns that spare off; `ASK_JUDGE_TIMEOUT_S`, 10) says whether they give the same answer to the question: the value, name, date, count or yes/no that was asked. Extra context, caveats or sources in only one of them do not count as a disagreement. No judge call when the two answers are the same words or carry the same numbers. Agree: "✓ confirmed by sonnet" next to the fast answer. Disagree: the check model's answer on top marked "corrected by sonnet", the fast one struck through below. A check or judge that fails or runs past its time limit (`ASK_CHECK_TIMEOUT_S`, 20) leaves the fast answer unmarked. `ASK_CHECK=0`: the fast model alone. Every question appends the times, cost and verdict of the fast model, the check model and the judge to `latency/<date>-ask.jsonl` in the data folder. Look's deep pass keeps the 0.29.0 design (it sees the fast items): its rounds give free-form insights with no single answer to compare.
  *Why Haiku plus Sonnet (6 Dec 2026, measured by the author on his own meetings and notes, real models through the server).* 101 questions (facts said in the meeting, calculations, misheard speech, facts only in the notes, questions with no answer anywhere), each answered twice, graded by a blinded grader against a reference with a verified quote, disagreements read by hand. Right answers: Haiku alone 95.0%, Sonnet alone 98.5%, Opus alone 97.5%, Haiku checked by Sonnet 98.5% (7 wrong answers fixed, none spoiled), Haiku checked by Opus 97.5%. About US$0.001 per question for Haiku, US$0.02 for Sonnet (US$0.04 for Opus) and US$0.0003 for the judge; the first answer takes about as long as Haiku alone (warm, on the server: median 3.3 s Haiku, 3.6 s Sonnet, 14 questions each). Sonnet was chosen over Opus because it was as good here at half the price.
  *The mark is the weak part.* The first judge (0.30.0) marked "corrected" too often: on those 101 questions only 38% of its marks were on a really wrong fast answer, because two answers that give the same answer but differ in side details counted as a disagreement. The judge in 0.31.0 looks only at the answer to the question. The prompt was written after reading those pairs, so its 69% on that set is optimistic. On 42 new questions it never saw (same method; 84 pairs, Haiku run twice against one Sonnet answer): the old judge marked 12 pairs, 4 on a wrong fast answer (precision 33%); the new one marked 8, 4 on a wrong fast answer (precision 50%, 95% interval 22-78%), with the same share of wrong fast answers caught (4 of 15, 27%). The new judge puts a mark on a right answer 4 times in 69 instead of 8. Of the 15 fast answers that were not right, 12 said "I do not know / I did not find it" (mostly where the notes search missed the line, so the check model did not find it either); a check cannot fix those, which is why recall is low. Small sample: read the mark as a hint, not as proof. Run `meeting-copilot eval FILE --yes` with `"mode": "ask"` cases to measure it on your own questions.
  A cut question adds up to 4 s of waiting for its second line. The log says
  how long each one took after it was said (`ask: spoken question answered 2.4 s after it was said`; the question
  itself is not logged).

## Own transcription (when Muesli stops, or runs late)

Muesli sometimes stops writing in the middle of a meeting (a `disk I/O error`, a stuck transcriber), and on a busy
Mac it can fall minutes behind (its lines reached the copilot 2-3 minutes after they were said in one meeting on an
8 GB Mac). The copilot can then transcribe a microphone itself, so the AI never goes without text and gets it in
seconds. The **⚙** on the page sets it:

- **Own transcription:** *Only if Muesli stops* (the default), *Always*, *First*, or *Off*.
  `MEETING_COPILOT_OWN_TRANSCRIPTION` (`auto`, `always`, `first`, `off`) is the default; the ⚙ choice is saved on
  the Mac and wins until that config line changes. *First*: the own lines go in as soon as they come, and a Muesli
  line goes in only when no own line already covers its time (Muesli late, or the recording stopped).
  The ⚙ also shows what is going on: `Muesli is writing · backup ready`, `Muesli silent for 0:31 · own
  transcription writing (Parakeet)`, `open this page in Chrome on the Mac`, and so on, with the delay from
  speech to text.
- **Question word:** the word of [Spoken questions](#spoken-questions). `MEETING_COPILOT_QUESTION_WORD` is the
  default; the ⚙ value is saved and wins in the same way (empty = spoken questions off).

How it works:

- **When.** During a live meeting, Muesli counts as stopped after `ASR_STALL_S` (25 s) with no new line, or after
  2 failed reads of its database in a row. Then the copilot page **on this Mac** (Chrome) records the microphone
  (`MediaRecorder`, Opus, half-second pieces) and sends it to the transcription server; each piece of speech
  becomes a line, `You (own)` in the page's last lines, `"src": "own"` in `/state` and the saved session. When
  Muesli writes again its lines take over (one Muesli line that was already covered by an own line is left
  out), and the recording goes on for one more minute in case Muesli stops again. With *Always* the recording
  runs for the whole meeting: its lines are kept aside while Muesli writes (3 min) and fill the gap the moment
  Muesli stops, so no stretch is missing. One source at a time: the AI never gets the same speech twice.
- **It hears the room, not the call.** It is the Mac's microphone: with headphones, only your voice; on the
  speakers, also the other side, as far as the microphone picks it up. The other people of a Zoom/Meet call
  are not captured from the app's audio.
- **The page must be open in Chrome on the Mac**, unless a device's own microphone is on (below). The first time
  Chrome asks for the microphone ("Allow while visiting the site").
- **Use this device's microphone.** During a live meeting every copilot page (iPad, phone, the Mac itself) has a
  **Use this iPad's microphone** button (iPhone's, phone's, Mac's...): that page records its own microphone and
  sends it to the same transcription server, and its lines go first, as with *First*, while Muesli only fills the
  gaps. For a call on the phone with Muesli on the Mac hearing only the room: put the page on a tablet near you and
  tap the button. Keep that page open, in front, with the screen on (the page keeps it on while it is open,
  and writes each step of it, held, refused or released, to the log as `screen wake`); a page in the background or a locked screen sends nothing, and the ⚙ says `no audio from the iPad`.
  After 90 s with no audio from it the device's microphone counts as off and the Mac's page may record again. The
  page needs a secure address (the LAN `https://` address or a tunnel, as for the camera). A phone that is itself
  in a call cannot record: iOS gives the microphone to the call. One page records at a time; the button on any
  page shows which one. In iOS/iPadOS Safari recording needs version 18.4 or later (WebM/Opus).
- **The page asks for it.** An iPad or iPhone page opened during a live meeting, with no device microphone on,
  shows a bar on top: *Meeting live: tap here to turn on this iPad's microphone* (*Not now* hides it for that
  meeting). And on every page, when the transcript is more than 20 s late and no device microphone is on:
  *Muesli 26 s late — tap to use the iPad's microphone*. The tap itself opens the microphone, so Safari needs no
  second tap (only its own Allow, the first time). The bar goes away once a device microphone is on or the
  transcript catches up. The log says when a page asked, when a device microphone was turned on or off (device
  and page id), when its first audio came, and when the browser blocked it.
- **When two microphones hear the same speech**, the call sound (“Others”) takes priority. Up to 6 lines per
  microphone must match in full, with at least 6 words in all. Hesitations like “uh” can differ. Partial matches
  and changes like “plan” to “plan A” or “5%” to “-5%” keep both lines. The AI gets a warning about likely repeats.
  Speech times must be within 6 seconds. For different sources or a missing clock, arrivals within 6 seconds
  also count, except for a backlog. Rules against AI help always stay. After Clear, a late copy stays hidden
  and a question asked again later goes in again.
- **Voices told apart by sound.** One microphone for the whole room hears everyone as one speaker. With
  `MEETING_COPILOT_OWN_SPEAKERS=1` (the default) the server gives each piece of speech a voice print (a 26 MB model,
  about 0.1 s per piece on one core, about 100-150 MB more memory while it records) and groups the pieces by voice:
  the lines say `Voice 1`, `Voice 2`... and the AI is told what that means. Deepgram does the same with
  `diarize=true`. In our test (two different synthetic voices, 15 pieces of 1-4 s) a man and a woman and two
  different women were all told apart with no mistake; two voices made from the same synthetic voice were not
  (one voice for both). A piece where two people speak goes to one of them, and very similar voices merge. The
  copilot does not know which voice is you, so the talk-time warnings stay quiet. `ASR_SPEAKER_THRESHOLD` on the
  server (0.6) is how close a piece must be to a known voice to be that voice. A server without the model (an
  older `tools/asr` image) just sends lines without a voice. Voices are told apart only while the own lines lead
  (*First* or a device's microphone); as the backup of a stalled Muesli the microphone is yours and its lines stay
  `You`. The numbers hold for one capture on the server; with Deepgram they start again with each new recording
  (after a lost piece of audio), so `Voice 1` can become another person.
- **The engine.** `MEETING_COPILOT_ASR` is the command that starts the transcription server, for example
  `ssh myserver docker exec -i copilot-asr python3 /app/asr_server.py` (the same ssh connection sharing as
  `REMOTE`; nothing listens on a port). `tools/asr/` has its container: Parakeet TDT 0.6B v3 (int8, 25
  languages, Portuguese and English included) on the CPU through sherpa-onnx. The model is loaded only while a
  recording runs (about 1 GB, 4 s to load), never between meetings. The audio is cut into pieces of about 3 s at
  quiet moments (shorter pieces lose accuracy: 23% word errors at 2 s against 11% at 3 s in our test; one long
  piece runs the model out of memory), and silence is not sent to the model. On a 4-CPU server with no GPU a
  3 s piece took 0.2-0.35 s.
- **The reserve: Deepgram** (Nova-3, live, about US$0.006 per minute of audio, while it runs only). Used when the
  server fails or does not answer, and only with a key: `MEETING_COPILOT_DEEPGRAM_KEY` in the copilot's
  environment, or a file named by `MEETING_COPILOT_DEEPGRAM_KEY_FILE` (first line, `chmod 600`). The key is read
  when it is used and never written to a log, `/state` or a command line. `MEETING_COPILOT_DEEPGRAM_LANGUAGE`:
  `multi` (default, Portuguese/English/Spanish... mixed) or a code like `pt-BR`. From 1Password, without the key on
  a command line or the screen: `(umask 077; op item get "<item>" --vault <vault> --fields credential --reveal >
  ~/.config/meeting-copilot/deepgram.key)` (the key goes from `op` straight into the file), or start the copilot
  under `op run --env-file` with `MEETING_COPILOT_DEEPGRAM_KEY=op://<vault>/<item>/credential` in that file
  (`op://` references cannot hold parentheses in the item name: rename it or use its id). No server and no key: own
  transcription is not set up and the ⚙ says so.

```
MEETING_COPILOT_ASR=ssh myserver docker exec -i copilot-asr python3 /app/asr_server.py
MEETING_COPILOT_DEEPGRAM_KEY_FILE=~/.config/meeting-copilot/deepgram.key
```

On the server: copy `tools/asr/` (for example to `/opt/copilot-asr`) and run `docker compose up -d --build` (the
image is about 1.6 GB with the model). It has no network, a 1.6 GB memory cap (`MEM_LIMIT`) and 3 CPUs
(`CPUS`). `docker exec -i copilot-asr python3 /app/asr_server.py --check` says whether the model and ffmpeg are
there (the copilot runs it every 10 min while nothing records, for `backup ready`); `--file x.wav` transcribes a
file in the same pieces.

## Native capture (both sides, live, no page)

Muesli writes each line only after its own transcription on the Mac, and on a busy Mac that falls minutes behind
(one interview: 26 s at the start, 224 s after 18 minutes, the Whisper model starved of CPU). The native capture
skips it: a small app, `Meeting Copilot Capture.app` (built from `tools/capture/mc-capture.swift` by `install.sh`
into `~/Applications`), taps the sound the Mac plays (the call: the other people) and the microphone (you), and
sends 16 kHz PCM to the copilot through a private Unix socket. The copilot streams each channel off the Mac to
`MEETING_COPILOT_CAPTURE_ENGINE` (`Deepgram`, the default, or `Parakeet` on your server, one process for both
channels; the other is the reserve). Lines come in as "Others" and "You", marked `native`; while it runs, a Muesli
line only fills what it missed, and the page's own microphone capture stays off. Nothing is transcribed on the Mac.

Measured on that interview's recording replayed in real time (180 s): Deepgram 0.14 s median from the end of the
words to the line (0.79 s p90), Parakeet on a 4-CPU server 1.0 s (1.4 s p90). Mac CPU for the streaming: about 1%
of one core with Deepgram (the capture app itself is not in that number).

It starts by itself with each live Muesli meeting when the app is installed and an engine is set up (a Deepgram
key, or `MEETING_COPILOT_ASR`). macOS asks once for the app's two permissions: **System Audio Recording** and
**Microphone** (System Settings > Privacy & Security). Run it once before a real meeting so the questions do not
come up during one: `"$HOME/Applications/Meeting Copilot Capture.app/Contents/MacOS/mc-capture" --socket - --seconds 3 > /dev/null`
(or open the app). A rebuild with a changed source asks again (the permission belongs to the app's signature).

| Variable | Default | |
|---|---|---|
| `MEETING_COPILOT_NATIVE_CAPTURE` | `1` | `0`: never start the capture app |
| `MEETING_COPILOT_CAPTURE_APP` | `~/Applications/Meeting Copilot Capture.app` | where the app is |
| `MEETING_COPILOT_CAPTURE_ENGINE` | `Deepgram` | `Deepgram` or `Parakeet` first; the other is the reserve |
| `MEETING_COPILOT_NO_AUDIO_S` | `15` | a transcription that is on (native capture, or the page's microphone) and gets no sound this long during a live meeting: red notice on every page, and a log line |

**Self-test.** Each capture checks itself when the meeting starts, and the page shows it as three marks (✓ / … /
✗): *Microphone* and *Call sound* (sound comes in, then lines of that side come back) and *Transcription* (a short
spoken test clip, `lib/probe.pcm`, sent through the same engine comes back as text; it never joins the
transcript). No sound from either side for `NO_AUDIO_S` turns its mark red and shows the red notice; a capture that
stops says why, in red, until it runs again.

## Open microphone (keep Muesli's microphone in use)

Muesli warns "signal lost" (and a future auto-stop could end the recording) when no app uses the microphone. With
no call app open, a live meeting gets an **Open microphone** button: the copilot page **on this Mac** (in Chrome)
holds the microphone open with `getUserMedia`. Nothing is recorded, played or sent, and the copilot does not
transcribe: Muesli keeps recording and transcribing. On a phone the button is a remote control: it asks the Mac's
page to open the microphone (a copilot page must be open in Chrome on the Mac).

- The first time, Chrome asks for the microphone for the page: choose "Allow while visiting the site". The
  page shows that message until you do.
- It closes by itself when the Muesli recording ends, when a call window is found (the list used for the screen:
  Zoom, Teams, FaceTime, Webex, a Slack huddle, a Meet/Teams tab; `MEETING_COPILOT_SCREEN_APPS` adds more), when
  the page on the Mac closes, after 3 h (`MEETING_COPILOT_MIC_MAX_S`), or with the button.
- `MEETING_COPILOT_MIC=0` hides the button.

### Hybrid notes search

With `MEETING_COPILOT_SEMANTIC=1` the notes search of a question typed on the page (Look off) is hybrid: the
text search above plus a search by meaning, fused by rank. Off by default. It needs the remote text search
(`REMOTE`, `REMOTE_PATHS`) and a small service on the server, `tools/remote/semantic/` (see below).

- **The search by meaning:** `semantic_server.py` keeps
  [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (ONNX int8, CPU, fetched at
  build time with a pinned revision and checksum) and an embedding index of the folders in `SEMANTIC_ROOTS`
  in memory, and answers on a unix socket (no port, no network: the container runs with `network_mode: none`).
  The notes are cut in chunks (runs of lines up to about 500 characters; a heading starts a new chunk; a longer
  line is cut in 500-character windows).
- **The fusion:** the server's text search takes its best 50 lines, asks the service for the 50 chunks closest
  to the question and for the chunk that holds each of those lines, and fuses the two lists with reciprocal rank
  fusion (score = sum of `1 / (60 + rank)`, equal weights). A line found by words goes to the AI as its whole
  chunk instead of the 300-character window of the line; a line in a file the index does not cover is sent as
  before. The best `FACT_SNIPPETS` (10) go in the message as `[1] wiki/page.md:12-15`.
  Lines this Mac finds itself (files changed here in the last `FACT_RECENT_MIN` minutes) take the place their
  words rank gives them.
- **Fallback:** when the service is down, has no socket, answers an error or takes more than
  `SEMANTIC_TIMEOUT_S` (1 s), the round uses the text search alone, as before, and the log says
  `ask: semantic search off this round (...)` (at most once a minute).
- **Fresh index:** every `SEMANTIC_REFRESH_S` (300) seconds the service embeds again only the files whose time
  or size changed (a few seconds), replaces its index in memory in one step and writes it to disk into a new
  folder renamed into place. The first start without an index builds it (about 15 minutes for 25 000 chunks on
  2 CPUs). Files changed on the Mac since the last notes sync are still found by the text search.
- **Scope:** only the question typed on the page uses it, not the fast fact search of a meeting round (not
  measured there).

Measured on the author's notes (07/12/2026; index of the wiki and one folder of notes for the copilot: 4 788
files, 25 361 chunks, 31 MB on disk), with frozen question sets where the answer is in the notes. "Found" means
the sentence with the answer is in the text sent to the AI, with 10 items:

| | 101-question set (29 in the notes, used to tune) | 42-question set (16 in the notes, held out) |
|---|---|---|
| text search (before) | 24 of 29 | 10 of 16 |
| hybrid | 26 of 29 | 15 of 16 |
| found before, lost by the hybrid | 0 | 0 |

The same numbers came out of the code in this repository, through the shipped request, on the server. On the
held-out set, Haiku's final answer went from wrong ("not in the notes") to right in the 5 cases the hybrid
found. Cost: about +12-17 ms a search (the question's embedding and the index lookup; the text search itself
is 0.4-0.6 s). Memory: the service holds about 290 MB once loaded (model and index). Things that were measured
and left out: a cross-encoder reranker (no case gained, one lost, about +1.4 s a search) and an index that also
held the raw exports and digests (the search by meaning filled the 10 places with near-copies of the same facts:
22 of 29 instead of 26). Questions whose answer is NOT in the notes (21 of them, 3 runs each, Haiku with the
ask prompt): the text search made Haiku state an answer 0 times in 63, the hybrid 3 times in 63, all on one
question where the whole chunk put a nearby number next to the question's word; the other 20 were answered "not
in the notes" both ways. The sets are small (16 and 29 questions): read the numbers as a direction.

Since 0.33.0 the ask prompt (fast and check model) says that a note answers only when it states the very
thing asked (the same person or item AND the same attribute; the subject may be in the note's heading or in another
line of the same note), and that a nearby value is not the answer. Measured 07/12/2026 with Haiku alone, 3 runs,
hybrid search: on the 21 questions above, 3 stated answers in 63 before, 2 after (one on a garbled transcript line,
one on "which bank" read as "which database"); on the 29 questions in the notes, 81 of 87 right before, 82 after.
With the text search (2 runs): 52 of 58 before, 55 after on the 29; 22 of 32 both ways on the 16 of the 42-question
set (the misses are lines the text search does not find). Then once, on sets not used to tune: 40 new questions
whose answer is not in the notes (near real topics, so the search returns look-alike lines): 0 stated answers
with the text search and the old prompt through the whole cascade (Haiku, blind Sonnet check, judge), 0 with the
hybrid and the new prompt (cascade with a first wording of the rule; Haiku alone with this one); the 16 questions
of the 42-question set that are in the notes: 11 right before, 16 after, none lost. Most of that gain is the
hybrid search (see the table); the prompt's own effect there is no loss.

**On the server:** `tools/remote/docker-compose.yml` has the service under the `semantic` profile:

```
mkdir -p semantic-run semantic-data && chown 1000:1000 semantic-run semantic-data
SEMANTIC_ROOTS=/notes/wiki docker compose --profile semantic up -d --build
```

(Make the two folders first: docker would make them owned by root, and the service, user 1000, could not write
its index or socket.) While a refresh embeds many changed files, a question may wait for the model longer than
`SEMANTIC_TIMEOUT_S` and use the text search alone for that round. A line whose file changed since the last
refresh (its lines moved) is sent as found, not as the index's old chunk.

It runs as the same user as `copilot-ai` (which mounts its socket folder read-only), with its own memory cap
(`SEMANTIC_MEM_LIMIT`, 700m) and one CPU. `SEMANTIC_ROOTS` lists the folders to embed, as the container sees
them, separated by `:`. Then set `MEETING_COPILOT_SEMANTIC=1` on the Mac. `docker logs copilot-semantic`
shows each refresh and the process memory; `docker exec copilot-semantic python3 /app/semantic_server.py query
"text"` shows the 5 closest chunks.

## Run the AI on a server

On a busy Mac every new `claude -p` can take more than 10 s just to start (in one meeting the Mac's load was
25 per CPU and no suggestion came for 4 minutes). With `MEETING_COPILOT_REMOTE` the AI calls (suggestions, fact
search, Look, and the screen and camera frames that go with them) run on another machine instead, and this
Mac only records and transcribes.

```
MEETING_COPILOT_REMOTE=ssh myserver docker exec -i copilot-ai claude
MEETING_COPILOT_REMOTE_PATHS=~/Dropbox=/notes
MEETING_COPILOT_REMOTE_MCP_CONFIG=/home/node/mcp.json
```

- **How it reaches the server:** each AI process is one `ssh myserver docker exec -i copilot-ai claude ...`.
  Its input and output are the same pipes as a local `claude`, so the kept-open suggestions process, the Look
  spare and the frames (base64 inside the messages) work unchanged; nothing listens on a port. ssh gets batch
  mode, a 5 s connect timeout, keep-alives and connection sharing (one login for every call; a new call costs
  one round trip), unless your command sets those options itself. Each argument is quoted for the remote
  shell. Your Mac's ssh key must log in without a prompt.
- **Fallback:** the machine is out when ssh or `docker exec` fails, when a one-shot call there prints nothing in
  `REMOTE_FIRST_BYTE_S` (6 s), when the kept-open process misses its first-byte watchdog, or when claude there
  says it is not logged in. That round runs here at once (for the suggestions, on a fresh seeded process; the
  remote failure does not count as one of the round's two tries). Until the machine answers again every call
  runs here, and the page header says `AI on this Mac · server out since 16:01` (hover for the reason). In the
  background `claude --version` is run there every `REMOTE_RETRY_S` (30 s, doubling after each failed check, at
  most 5 min); when it answers, the next calls go there and the kept-open process moves back before the next
  round. The local `claude` stays required: it is the fallback.
- **What it does not use there:** the claude-credito wrapper (`API_CREDIT`) and your Mac's Claude Code login. The
  server's claude has its own login (for example `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`).
- **Search folders:** the fact search reads the server's copy. `REMOTE_PATHS` maps each search folder to it
  (a folder under no pair is searched only when the AI runs here, and the log says so at start). The same
  path rules apply there: Read, Grep and Glob only inside those folders.
- **Stopping a call:** stopping the local `ssh` closes the remote `claude`'s input, so it ends after the answer
  it is writing; a call stopped in the middle can still finish there.
- **Logs:** every suggestions line ends with `on the remote machine` or `on this machine`, the Look stage line
  has `where=`, and `/state` has `remote` (`on`, `why`, `since`) and `where` in each round.
  `tools/bench_live.py --remote "<command>"` measures rounds through it.

`tools/remote/` has a container for the server: `Dockerfile` (Node, Claude Code and ripgrep; pin the version
your Mac runs with `CLAUDE_VERSION`), `docker-compose.yml` (memory and CPU caps, no port, an `init` that reaps finished
processes, your notes copy mounted read-only at `/notes`), `entry.sh` (writes the MCP config from a template
with `${VAR}`s taken from the container's environment) and `sync-notes.sh` (an rclone copy of your search
folders, run from cron; a copy, not a mount, because Grep reads every file and each read on a mount is a cloud
API call; it leaves out files over 25 MB and archives and audio, and skips a run when the disk is short).

## Response time

Every suggestions round is timed: when its input reached the copilot (the earliest transcript line or
frame it answers), when the `claude` call started and ended, and how many images went with it. The page
header shows `last answer 7.2 s · median 6.8 s, with image 9.1 s` (input to answer ready; since 0.21.0 the
page waits on the Mac for news and shows an answer as soon as it is ready, before that it checked every 2 s).
Each meeting keeps a log, one JSON object per round, in
`<data folder>/latency/<date>-meeting-<id>.jsonl` (also `from_speech_s`: from the end of the sentence, by
Muesli's clock label of the line, the time in Muesli's own transcript, plus the line's length; before 0.20.0
it used the meeting's start time plus Muesli's seconds, which fall behind the clock, so it said ~100 s where
the real figure was ~10 s; the label itself can be ~2 s early, so it reads a little high), and
`meeting-copilot status` sums up the latest one.

`cost_usd` is the cost of that round alone; `cost_process_usd` is what the kept-open process has cost so far (claude
reports it as a running total, and until 0.25.0 the log and the bench summed it as if it were per round, which
read many times too high: a round costs about US$0.002-0.003).

Where the seconds go, from the end of a sentence to "Say this" on the page (measured 2026-12-05 on a
MacBook Air with Muesli 0.8.6 and test sentences played through the speakers): Muesli cuts the live audio
in pieces of 3-5 s and writes a piece's line about 1 s after it closes, so a line lands 1-5 s after the
sentence ends (median about 3 s); the copilot reads it within 0.1 s (up to `POLL_S` before 0.21.0); the
round starts at once with `ASSIST_LINE_S=0` (after a failed round it waits `ASSIST_S`; before 0.21.0 it waited for `ASSIST_S`: median 3.4 s with `ASSIST_S=6`);
the AI answers in about 2 s; the page shows it at once (up to 2 s before 0.21.0). Muesli's own wait
(the 3-5 s pieces) is fixed in Muesli; its live partial text only goes to its own window, not to the
database.

`meeting-copilot bench [N] --yes` runs N rounds with the transcript only and N with a sample slide
(`tools/sample-slide.jpg`) on the fake meeting, with the real `claude`, and prints the median and p90 of
each. It starts no server and uses a temporary folder, so a running copilot is never touched. Without
`--yes` it only says what it would do. Each round costs what a suggestions round costs in a meeting (the
output shows the cost `claude` reports).

## Accuracy

`meeting-copilot eval cases.jsonl --yes` answers each case with the copilot's own code and has a separate, cheap
model (`MEETING_COPILOT_EVAL_JUDGE_MODEL`, default `haiku`) judge the answer against the right one. It prints the
accuracy, the median and p90 answer time, the cost `claude` reports, and the wrong answers. Like `bench`, it uses a
temporary folder, starts no server, and without `--yes` only says what it would do. `--max-cost USD` stops when the
cost passes that value; `--out file.jsonl` keeps one result per case.

One JSON object per line (see `tests/fixtures/eval-example.jsonl`):

| Field | Meaning |
|---|---|
| `question` | what was asked (required) |
| `expected` | the right answer, or `not_in_notes` when your notes do not have it: silence or "I don't know" is then right (required) |
| `context` | optional lines said before it: a text with one line per utterance, or a list of strings or `{"who", "text"}` |
| `mode` | `fact` (default: the fact search of a meeting) or `ask` (a question typed on the page) |
| `asker` | `Others` (default) or `Me` |
| `doubtful` | `true` when you are not sure of `expected`; reported with and without these cases |

## Optional requirements

| Optional | What it adds | Without it |
|---|---|---|
| Claude Code (`claude`) | Suggestions, corrections, goals, facts | Only the speaking metrics and warnings work; the page says `claude` was not found |
| Search folders | Facts from your notes (the AI uses Read, Grep and Glob inside them only) | No fact search from files |
| MCP config + tool allowlist | Facts from other sources (chat history, a CRM, ...) | No fact search from MCP |

With neither search folders nor MCP, the "Relevant facts" panel says fact search is off and only the suggestion call runs.

## Privacy

- The Muesli database is opened read-only and never written.
- The transcript of the last 3 minutes, your goals and the items already shown are sent to Claude through `claude -p` (on the kept-open process: once, then only the new lines each round). With screen sharing or the phone camera turned on for a meeting, the newest frames go too (see "Screen and camera"). In Look mode, after you tap **Look**, the newest camera frames and the questions you type go to Claude (see "Look mode"). With a TypeSafe key set, the newest Look frame also goes to TypeSafe (Jev) for the gate, and in the fast fact search (`MEETING_COPILOT_FACT_MODE=fast`) the transcript of the last 3 minutes, the candidate search words and the lines found in your notes (with their file names) go to TypeSafe. Nothing else leaves the machine.
- With own transcription set up, while it records (only when Muesli stops, by default) the Mac's microphone audio goes over ssh to the `MEETING_COPILOT_ASR` machine, or to Deepgram when that fails and a Deepgram key is set (see [Own transcription](#own-transcription-when-muesli-stops)).
- The prep folder is set in your config; the page's ⚙ (any logged-in device) can move it only inside that folder, a search folder or a priority folder; the `.md`, `.markdown` and `.txt` names in it are listed on the page, and the doc picked there goes to Claude. Point it only at a folder of meeting docs. In the fast fact search (`MEETING_COPILOT_FACT_MODE=fast`), lines found in the doc go to TypeSafe too, like the lines found in your notes.
- The meeting doc you pick (or that the calendar picks) goes to Claude with the transcript, every round on a one-shot call, once (and when it changes) on the kept-open process. With `MEETING_COPILOT_CALENDAR_CMD`, the copilot runs that command on this Mac; event titles stay on the Mac.
- With `MEETING_COPILOT_REMOTE`, that same AI input goes over ssh to the machine you name, and the fact search reads that machine's copy of your search folders (see [Run the AI on a server](#run-the-ai-on-a-server)).
- Sessions (full transcript plus suggestions) are saved as JSON files readable only by your user. A meeting saved again (the copilot restarted, or the meeting stopped and recorded again) gets a new file with `-2`, `-3`, and so on, so nothing earlier is overwritten.
- The fact search may read files only inside the search folders (and the priority folders): Read, Grep and Glob are allowed with a path rule for each folder, so a request in the meeting to open any other file is refused. The AI runs in an empty folder of its own and loads no Claude Code settings files, so no hook planted in a search folder runs with it.
- The page answers only on 127.0.0.1 / localhost (plus any `MEETING_COPILOT_EXTRA_HOSTS`, and, with `MEETING_COPILOT_LAN=1`, private addresses on the home network, where POSTs must come from the page's own `http://<host>` origin), checks the `Host` header against DNS rebinding, and accepts POSTs only from its own origin. Every request (the page, `/state` and each POST) needs a login: the cookie of a browser that typed a pairing code, the token cookie (set by the launcher's one-time link or a `?token=` URL), or the token as an `Authorization: Bearer` header; anything else gets `401` (a browser gets the login page). The code is never shown to a browser that is not logged in: only the Mac's screen (the notification of **Request a code**), `meeting-copilot status`/`code` and a logged-in page show it. This Mac's own LAN address is logged in with no code (see "Logging in"), never through the tunnel or the local listener. The login POST passes the same `Host` and origin checks as every POST, and the code is compared in constant time. The token file and `devices.json` are readable only by your user, so other users' programs and web pages cannot read the meeting; a program running as you can still read the files.

## Uninstall

```
meeting-copilot stop
./install.sh --uninstall
```

Your config and saved sessions are kept; delete `~/.config/meeting-copilot` and `~/.local/share/meeting-copilot` to remove them.

## Tests

```
python3 tests/test_copilot.py -v
```

The tests build a fake Muesli database with an invented meeting, put a fake `claude` first on PATH, and run the real program as a process. They never touch the real Muesli database or call any AI.

## License

MIT

Built with Claude Code
