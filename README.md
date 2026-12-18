# nodalit.com

Static site, served by nginx (Docker) via Dokploy; auto-deploys on push to `master`.

- `src/` — source (index.html, css/, js/)
- `npm run build` — builds `src/` into `index.html` + `app.<hash>.js` in the repo root
- `forslag/<token>/` — client proposals (noindex; `robots.txt` disallows `/forslag/`)
- `email/` — hosted assets for the email signature (`email-signature/`)

The Dockerfile copies only named files; a new top-level file needs a COPY line (and a `!` line in `.dockerignore`).
