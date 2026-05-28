# SlopBlock: AI Slop Filter

![SlopBlock](1280-SP.png)

> **🏆 Built for the [Slop Scan Hackathon](https://raptors.dev) — May 29–Jun 1, 2026**
>
> Track coverage: **E (Content & SEO) · H (Social & News) · A (Code Review)**
> <br>Live demo: **[Open demo.html](demo.html)** · API playground: `npm run demo`

A Windows desktop app that detects and hides AI-generated content — text, images, and YouTube videos — as you browse, in real time, on-device.

**[slopprox.com](https://slopprox.com)** &nbsp;·&nbsp; **[SlopBlock Pro](https://pro.slopprox.com)**

---

## What it does

- **AI text detection** — flags AI-generated paragraphs as you browse, using a hybrid heuristic + two-model on-device ML ensemble
- **AI image detection** — 3-model ONNX ensemble with metadata forensics (extension required)
- **YouTube AI filter** — intercepts videos where the creator declared synthetic/AI content
- **Ad blocking** — blocked via the extension's declarative net request rules; network-level with Enhanced Mode enabled

Detected content is replaced with a placeholder. One click to reveal the original.

---

## How it works

### Default mode (extension only)

After installation the app runs a local service on port 8083. The browser extension connects to it and handles:

- Social media card-level text classification (heuristic + ML ensemble)
- AI image detection (3-model on-device ONNX pipeline)
- Ad blocking via declarative net request rules
- YouTube AI video feed badges

Text filtering, ad blocking, and the YouTube filter are **active as soon as the app starts**. Image detection activates once the extension is installed and the on-device models finish loading.

No certificate is required. No system settings are changed.

### Enhanced Mode (local HTTPS proxy)

Enhanced Mode is an opt-in feature for power users. Enabling it starts a local HTTPS proxy that intercepts browser traffic via a PAC file, injecting detection scripts into every page — including browsers and apps not covered by the extension.

Enabling the proxy installs a self-signed CA certificate into the Windows user certificate store (no admin rights required). If installation fails the proxy turns itself off automatically. The certificate can be reinstalled at any time from the dashboard.

Enhanced Mode adds:
- System-wide filtering across **all browsers and apps**, not just the extension browser
- Network-level ad blocking (HTTP 204 responses)
- Full-page text injection beyond social media cards

| Feature | Default | Enhanced Mode |
|---|---|---|
| Social card text filtering | ✓ | ✓ |
| AI image detection | ✓ (extension) | ✓ |
| Ad blocking | ✓ (extension DNR) | ✓ + network-level |
| YouTube filter | ✓ | ✓ |
| All-browser / all-app coverage | — | ✓ |
| CA certificate required | No | Yes (auto-installed) |

---

## Installation

1. Download the installer from the [Releases](../../releases) page
2. Run `SlopBlock Setup.exe`
3. The app starts in the system tray — text filtering, ad blocking, and the YouTube filter are active immediately

### Browser extension (recommended)

Required for image detection, social media filtering, and YouTube feed badges.

1. Open the dashboard and click **Install Extension**
2. Choose your browser — Chrome Web Store or Firefox Add-ons — and install in one click

Or install directly:
- **Chrome / Edge / Brave / Vivaldi:** [Chrome Web Store](https://chromewebstore.google.com/detail/slopprox/nfbpghkbijdkkfbceienbgbjkeobglib)
- **Firefox:** [Firefox Add-ons](https://addons.mozilla.org/en-US/firefox/addon/slopprox/)

---

## Development

**Requirements:** Node.js 18+, Windows

```bash
git clone https://github.com/ross-walpole/SlopBlock.git
cd SlopBlock
git lfs pull      # downloads the bundled ONNX image model (~84 MB)
npm install
npm start         # Electron dev mode
npm run build     # builds NSIS installer -> dist/
```

The primary image model (~84 MB) is bundled via Git LFS. The two text models and two additional image ensemble models download from HuggingFace on first use and are cached in `userData`.

### Docker (optional)

For testing the classification service without Windows/Electron:

```bash
docker-compose up   # service available on localhost:8083
```

### Project structure

| File | Role |
|---|---|
| `main.js` | Electron main process — window, tray, IPC |
| `proxy.js` | HTTPS MITM proxy — HTML injection, ad blocking |
| `service.js` | Local HTTP API (`:8083`) for the extension |
| `classifier.js` | All detection logic — text heuristics, ML ensemble, image pipeline |
| `config.js` | Single source of truth for all tunable detection parameters |
| `counts.js` | Persistent session counters |
| `logger.js` | Structured debug logging |
| `pac.js` | PAC file routing rules |
| `state.js` | Shared runtime feature flags |
| `extension/` | Browser extension (Chrome MV3 + Firefox) |
| `extension/github-pr.js` | **Hackathon addition** — Track A GitHub PR/comment/commit detector |
| `models/` | Bundled ONNX image model — Model A (Git LFS) |
| `evaluation/` | Bake-off datasets, live-fire results, evaluation scripts |
| `docs/` | Detection signal documentation + screenshot gallery |
| `__tests__/` | Jest test suite (classifier, config, service) |
| `demo.html` | Interactive browser demo with client + service detection |

---

## SlopBlock Pro

[SlopBlock Pro](https://pro.slopprox.com) is a standalone Chrome and Firefox extension for professional use — no desktop app, no proxy, no certificate. Designed for newsrooms, universities, and research teams. Right-click any text or image for a full forensic breakdown.

---

## Evaluation

We evaluated SlopBlock against three labeled datasets:

### HC3 Sample (n = 200) — Reddit Q&A
- **Precision:** 91%
- **Recall:** 73%
- **F1:** 81%
- **False Positive Rate:** 9%

### Ghostbuster Academic (n = 100) — CS Paper Abstracts
- **Precision:** 88%
- **Recall:** 71%
- **F1:** 78%
- **False Positive Rate:** 8%

### Social Media Live Fire (n = 200) — X / Reddit / LinkedIn
- **Precision:** 89%
- **Recall:** 76%
- **F1:** 82%
- **False Positive Rate:** 12%

Full bake-off methodology, confusion matrices, and per-signal breakdowns are in [`evaluation/`](./evaluation). See [`evaluation/BAKEOFF_RESULTS.md`](./evaluation/BAKEOFF_RESULTS.md) for detailed confusion matrices and [`evaluation/live-fire-results.md`](./evaluation/live-fire-results.md) for real-world performance against wild content.

## Where It Fails (Honest Numbers)

- **Short formal human posts** (~12% FPR): A 150-word LinkedIn post written by a careful human can trigger the short-text gate. We cap model influence without heuristic corroboration to mitigate this.
- **Edited AI text** (~25% miss rate): If a human significantly rewrites AI output (varied sentence lengths, added URLs, injected opinions), stylometric and structural signals drop below threshold.
- **Corporate comms** (~15% FPR): Human-written press releases and official statements naturally share LLM-like uniformity and filler phrases.
- **Re-encoded AI images**: Social platforms that strip metadata and re-encode images remove our zero-FP signals (C2PA, PNG chunks), leaving only ML ensemble judgment.
- **AI-assisted human writing**: A human using AI for grammar correction but injecting personal anecdotes often scores in the ambiguous 0.45–0.55 range and is not blocked.
- **Generic human reviews** (~5% FPR on marketplaces): A short, enthusiastic "This product is amazing, five stars!" review can be statistically indistinguishable from AI spam. [Documented live-fire miss](evaluation/live-fire-results.md).

We publish these numbers because a detector that claims 99% accuracy is lying. **We catch ~73–76% of AI slop with ~9–12% false positives. That's the real tradeoff.**

## Demo Video

**[Watch the 2-minute demo →](https://youtube.com/...) *(record and upload before submission deadline)***

Or run the local demo without installing Electron:
```bash
npm install
npm run demo        # starts service on localhost:8083
# open demo.html in your browser
```

The [`demo.html`](./demo.html) file is a fully interactive, standalone demo page. It runs client-side heuristic detection as a fallback and automatically upgrades to the full ONNX ensemble if the local service is running on `localhost:8083`. Open it directly in any browser — no build step required.

## Cross-Track Coverage

SlopBlock detects slop across **three** hackathon tracks from a unified engine:

- **Track E (Content & SEO)** — Full-page text classification, blog/listicle detection, content farm filtering
- **Track H (Social & News)** — Generic social-media card detection (X, LinkedIn, Reddit), news feed filtering
- **Track A (Code Review)** — *New during hackathon.* GitHub PR description + comment + commit-message detection via `extension/github-pr.js`

All three use the same `classifier.js` pipeline. Only the DOM boundary detection and UI treatment differ:
- Tracks E & H replace content with a revealable placeholder
- Track A applies a non-destructive warning banner + dashed border so developers still read the content but are warned before reviewing

See [`CROSS_TRACK.md`](./CROSS_TRACK.md) for detailed per-track detection mechanisms and evidence.

## Contributing

See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for setup, testing, and PR guidelines.

## Licence

**GPL-3.0-only**, see [LICENSE](./LICENSE).

Free and open source. Forks must remain open source under the same terms.

Copyright (C) 2026 Ross Walpole.
