# Brand assets

Exported straight from the live mark in `dashboard_template.html` / `dashboard.py`'s
`FAVICON_SVG` - not redrawn by hand, so these are pixel- and color-exact to the site.
Regenerate with `python _generate.py` (needs `playwright install chromium`) after any
change to the logo markup, colors, or fonts in the app.

## Colors

| Name    | Hex       | Use                                    |
|---------|-----------|-----------------------------------------|
| `--ink`  | `#14110F` | The "E" mark's fill, dark-mode background |
| `--lime` | `#CCFF33` | The "E" mark's background tile          |
| `--cream`| `#FFF9EC` | Light-mode background                   |

Fonts: **Bricolage Grotesque** (weight 800) for the wordmark, **Hanken Grotesk** for the
"by Guaq AI" byline. Both via Google Fonts - see the `@import`/`<link>` in
`dashboard_template.html`'s `<head>`.

## Files

**Icon mark (the tilted "E" tile) - vector source of truth:**
- `icon.svg` - the actual SVG this repo serves at `/favicon.svg`. Use this wherever a
  vector icon is accepted (app manifests, README badges, social previews).

**Icon mark - raster, for places that require a fixed-size bitmap:**
- `icon-16.png`, `icon-32.png` - classic favicon sizes (also baked into `favicon.ico`)
- `icon-48.png` - Windows taskbar / desktop shortcut
- `icon-192.png`, `icon-512.png` - PWA manifest (`android-chrome-192x192` /
  `-512x512` naming convention)
- `apple-touch-icon-180.png` - iOS home-screen icon, opaque cream background (Apple
  ignores alpha transparency on this one and renders it as solid black otherwise)
- `favicon.ico` - multi-resolution (16/32/48) ICO for browsers that still ask for it by
  that name; the live site also serves `icon.svg`'s SVG body at both `/favicon.ico` and
  `/favicon.svg` (see `dashboard.py`), so this file is for offline/downstream use
  (email templates, desktop shortcuts) rather than the deployed site itself.

**Full wordmark ("Employed by Guaq AI"), raster, 3x scale for crisp use up to large
display sizes:**
- `wordmark-light.png` - on the cream/light background
- `wordmark-dark.png` - on the ink/dark background

No vector wordmark is exported: the mark is set live in a licensed webfont
(Bricolage Grotesque), and converting text to outline paths would fork it out of sync
with any future copy or font change on the actual site. The running site is the source
of truth for the wordmark; these PNGs are a faithful high-resolution capture of it for
places that need a static file (deck slides, `npm`/GitHub README badges, email
signatures) - regenerate rather than hand-edit if the mark ever changes.
