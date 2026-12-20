# SpecForge QA website

A self-contained static site: no npm, no build step, no CDN, no tracking.

## Preview locally

```bash
python -m http.server 8000 --directory site
# open http://127.0.0.1:8000/
```

## Files

| File | Purpose |
| --- | --- |
| `index.html` | Hero, interactive playground, features, pipeline, docs, guardrails |
| `styles.css` | Responsive dark/light theme, animations, zero external assets |
| `app.js` | Playground simulation, docs tabs, copy buttons, nav, counters |
| `config.js` | Optional GitHub repo URL, filled in by `push-to-github.ps1` |

## Deploy

`.github/workflows/pages.yml` deploys the `site/` directory to GitHub Pages on every push to `main` that touches `site/`, and can also be run manually with `workflow_dispatch`. In the repository settings, choose **Settings → Pages → Source: GitHub Actions** once; after that the workflow owns deployment.

The playground is a **browser-only simulation** of a real `specforge run` — it explains the shape of the pipeline without needing a backend. It validates that a clause defines a heading, `**Request:**` and `**Expect:**` before planning, reports malformed clauses as `invalid spec`, and marks AI synthesis as opt-in. Real execution is documented in the root `README.md`.
