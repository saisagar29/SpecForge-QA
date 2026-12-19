# Publishing SpecForge QA to GitHub

Published state: the repository lives at <https://github.com/saisagar29/SpecForge-QA>, `main` is pushed, `site/config.js` carries the repo URL, and the Pages workflow deploys `site/` on every push that touches it.

## Updating the published site

```powershell
git add site pyproject.toml
git commit -m "Wire repo links into site and package metadata"
git push origin main
```

A push touching `site/**` triggers **Deploy SpecForge QA site**; a push touching `specs/**`, `packages/**`, `k6_scripts/**` or `pyproject.toml` triggers **SpecForge CI**, which runs the self-tests (`python -m pytest tests -q`) plus parse/generate/run gates.

## Enable GitHub Pages (once, if the site URL 404s)

In the repository: **Settings → Pages → Build and deployment → Source: GitHub Actions**.

## First-time setup on a new machine (reference)

```powershell
winget install --id GitHub.cli
gh auth login
```

Choose **GitHub.com → HTTPS → Login with a web browser**, verify with `gh auth status`, then use `.\push-to-github.ps1` to create the remote and push `main`.
