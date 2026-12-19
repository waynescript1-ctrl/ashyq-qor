# Devices: Android, iOS, Windows, macOS, Linux

There are two ways to use Ashyq Qor on a device:

1. **Open the page and install it as an app** (any phone or computer with a current browser). The page is an
   installable web app: a manifest (`web/manifest.webmanifest`), icons, and a service worker (`web/sw.js`) that
   keeps the page and the last public numbers you loaded, so it opens without a connection.
2. **Run the whole app yourself** with Python or Docker (Windows, macOS, Linux): the server, the page, the
   audit and the tools.

Addresses: the static copy is at [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev) (frozen testnet data,
read-only); a local run serves the page at `http://127.0.0.1:8000` (or the port `python -m tools quickstart`
prints).

## Install the page as an app

| Device | Browser | How |
|---|---|---|
| Android | Chrome, Edge, Samsung Internet | Open the page. The page shows "Install app" when the browser offers it; or browser menu → "Install app" / "Add to Home screen". |
| iPhone, iPad | Safari (iOS 16.4+ also Chrome, Edge) | Open the page, tap Share, then "Add to Home Screen". The page says this in kk / ru / en; there is no install button on iOS. |
| Windows | Chrome, Edge | The install icon at the right of the address bar, or "Install app" on the page. It gets a Start menu entry and its own window. |
| macOS | Chrome, Edge; Safari 17+ | Chrome / Edge: as on Windows. Safari: File → "Add to Dock". |
| Linux | Chrome, Chromium, Edge | As on Windows. Firefox opens the page but does not install web apps. |

What the installed app does offline:

- the page itself (scripts, styles, fonts, icons) comes from the device's cache; new files are fetched in the
  background and used on the next start;
- public reads (`/api/campaigns`, a campaign's ledger, proposals, the audit report, health) are fetched from
  the network first; if the network is gone, the last good copy is shown with the line
  **"Offline copy, as of &lt;time&gt;"** above the page;
- nothing secret is kept: writes, donor-code lookups, receipts, QR pictures (they carry a payment link),
  paid-report quotes and the ask box always go to the network and are never stored. `#/mine` sends nothing
  at all (the code is checked inside the page against the public ledgers it already has, `web/mine.js`), and
  the worker never sees the part of an address after `#`;
- donating and voting need the network and a Zcash wallet, as before.

The static copy works the same: its data is part of the page (`snapshot-data.js`), so after the first visit
it opens offline in full. Opened as a file (`index.html` from disk) it runs without the worker.

Install needs HTTPS or `localhost`/`127.0.0.1`. A local server opened from another device over the LAN
(`http://192.168.x.x:8000`) works as a page but browsers do not install it or start the worker there; put it
behind HTTPS (`python -m tools share` prints a tunnel command) if phones on your network should install it.

## Run the whole app yourself

Python 3.12 or newer. The same commands on every desktop OS; only the venv activation differs.

| OS | Python | Activate the venv |
|---|---|---|
| Windows | `python` (python.org or `winget install Python.Python.3.13`) | PowerShell: `.venv\Scripts\Activate.ps1`; Git Bash: `. .venv/Scripts/activate` |
| macOS | `python3` (python.org or `brew install python`) | `. .venv/bin/activate` |
| Linux | `python3` (Debian / Ubuntu: also `sudo apt install python3-venv`) | `. .venv/bin/activate` |

```bash
python3 -m tools quickstart      # Windows: python -m tools quickstart; makes .venv, checks, starts the demo
```

or by hand:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m tools demo             # offline demo chain, http://127.0.0.1:8000
```

Docker (Windows and macOS: Docker Desktop; Linux: Docker Engine), from the repository root:

```bash
docker compose -f docker-compose.demo.yml up --build    # read-only demo on demo data: http://127.0.0.1:8787
docker compose up --build                               # live testnet: watch-only zecd + the app (docs/LIVE_RUN_HOWTO.md)
```

The static copy for any web host: `python -m tools snapshot --out dist/snapshot` writes a folder with the page,
the manifest, the worker and the icons; upload it as it is.

Android and iOS do not run the Python server; use the page (above). On Android, Termux can run
`python -m tools demo`, but we have not tried it.

The new icons are drawn by `python -m tools.icons` from the favicon's mark; run it again only if the mark
changes.

## What was verified, and where

Only what we ran ourselves (20 Dec 2026):

| Where | What ran | Result |
|---|---|---|
| Windows 11, headless Chromium (Playwright) | `tests/test_pwa.py`: the worker registers with the page's scope; after one visit the front page reloads with the network off, from the cache, with the "Offline copy, as of …" line in en / ru / kk; the line goes when the network is back; on `#/mine` typing a code makes no request and adds nothing to the cache; the cache holds only the page and public reads | pass |
| Windows 11, headless Chromium with an iPhone Safari user agent | the install bar shows the Share → "Add to Home Screen" line and no button, follows the language, and "Not now" lasts after reload | pass (an emulated user agent, not an iPhone) |
| Windows 11, headless Chromium, a synthetic `beforeinstallprompt` event | "Install app" appears and calls the browser's prompt | pass (the event was made by the test, not by Chrome's install rules) |
| Windows 11, Python 3.13 | the server sends the manifest as `application/manifest+json`, the worker with `worker-src 'self'` in the CSP; `python -m tools snapshot` puts manifest, worker and icons next to `index.html` | pass |
| Windows 11, headless Chromium, the snapshot folder on a plain local HTTP server | the worker registers; with the network off and the server stopped, the front page reloads the same from the cache | pass (run by hand, not a test) |
| CI: Ubuntu, Windows, macOS | the test job (`.github/workflows/ci.yml`) now runs on `macos-latest` too | added, not yet run |

Not verified on a device: a real Android phone or emulator, a real iPhone or iPad, a real install prompt in
desktop Chrome or Edge, Safari on macOS, Firefox, the Docker images on macOS, the Python app on macOS or Linux
by hand (Ubuntu runs it in CI), and the installed app on [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev)
after the next deploy.
