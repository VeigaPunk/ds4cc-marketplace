# omegaG on ds4cc.com

Product site for **omegaG** (formerly DS4CC), served at:

**https://ds4cc.com/omegag/**

| Page | URL |
|------|-----|
| Product page — the omp button map, install, specs | https://ds4cc.com/omegag/ |
| Mapping guide — every button key and action | https://ds4cc.com/omegag/mapping.html |

Source of truth: [`VeigaPunk/omegaG`](https://github.com/VeigaPunk/omegaG) → `website/`.
The mapping guide is generated there from `docs/MAPPING.md`.

**Do not edit this directory by hand.** It is written by the omegaG repository:

```bash
# in a checkout of VeigaPunk/omegaG
website/sync-ds4cc.sh /path/to/ds4cc-marketplace/omegag
```

The script runs the site's accuracy checks, copies the pages and the assets they
use, adds `<base href="/omegag/">`, rewrites canonical / Open Graph / Twitter
URLs to ds4cc.com, and deletes files the site no longer ships. `website/tools/`
never lands here. Both pages are listed in the repository-root `sitemap.xml`.

## Other surfaces

| Surface | URL |
|---------|-----|
| ds4cc.com path (this) | https://ds4cc.com/omegag/ |
| GitHub Pages (primary) | https://veigapunk.github.io/omegag-site/ |
| Org Pages | https://vgpnk-holdings-llc.github.io/omegaG/ |
| Vercel | https://omegag.vercel.app/ |
