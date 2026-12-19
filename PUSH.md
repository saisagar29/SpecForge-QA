# Publishing SpecForge QA to GitHub

The repository is prepared locally and committed. GitHub authentication is the only remaining step.

## 1. Install and authenticate GitHub CLI (once)

```powershell
winget install --id GitHub.cli
gh auth login
```

Choose **GitHub.com → HTTPS → Login with a web browser**. When it finishes, verify:

```powershell
gh auth status
```

If you prefer not to install `gh`, make sure Git Credential Manager is configured and a personal access token with `repo` scope is available to Git.

## 2. Push

From this directory:

```powershell
.\push-to-github.ps1
```

The script asks for your GitHub username and repository name, writes the repo URL into `site/config.js` so the website links point at the right place, commits that change, creates the `origin` remote and pushes `main`.

## 3. Enable GitHub Pages

In the new repository: **Settings → Pages → Build and deployment → Source: GitHub Actions**.

The `.github/workflows/pages.yml` workflow then publishes `site/` automatically. You can also run it manually from **Actions → Deploy SpecForge QA site → Run workflow**.

## 4. What gets published

- The Python package, specs, workflows and self-tests.
- The static site in `site/` at `https://<username>.github.io/<repo>/`.
- Generated `artifacts/` and `generated/` contents are intentionally ignored; the folders keep `.gitkeep` placeholders.

## Manual alternative (no helper script)

```powershell
git remote add origin https://github.com/<username>/<repo>.git
git push -u origin main
```

Then edit `site/config.js` by hand and push that one-line change.
