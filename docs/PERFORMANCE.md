# First-load performance of the web page

Measured 19.12.2026 with headless Chromium (Playwright), cold cache, 390x844, the demo app on the
MockChain, page opened until the first fundraiser card is drawn ("interactive"). Median of 5 runs
on localhost and 3 runs under emulated slow 4G (1.6 Mbit/s, 150 ms latency). Numbers are from this
machine; compare the two columns, not the absolute values.

| | before | after |
|---|---|---|
| requests | 13 | 13 |
| bytes on the wire (index, CSS, JS, fonts, picture) | 522 137 | 353 918 |
| interactive, localhost | 170 ms | 160 ms |
| interactive, slow 4G | 2 604 ms | 1 569 ms |
| load event, slow 4G | 3 002 ms | 2 186 ms |

What changed (api/main.py, web/index.html):

* text files (HTML, CSS, JS) are gzip-compressed; `/api/*` answers are not, so nothing a donor sends
  can be compressed together with a secret (BREACH), and they are small anyway;
* fonts, pictures and SVG are cached for 7 days; HTML, CSS and JS use `no-cache` (revalidated by ETag);
* the three app scripts are `defer`; only the 588-byte theme script stays blocking, to avoid a flash.

What is left: 195 KB of fonts (already woff2) and the 10 KB knot picture. No third-party requests.
Rerun: start `python -m tools demo`, open the page in a fresh browser context, read
`performance.getEntriesByType("resource")` (`encodedBodySize`). `python -m tools bench` prints the
file sizes without a browser.
