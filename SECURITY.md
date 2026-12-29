# Security Policy

## Supported versions

Only the latest version on the `main` branch receives fixes.

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report them privately using GitHub's
**Report a vulnerability** button on the repository's **Security** tab, with steps to reproduce.
You can expect an initial reply within a week.

## Design notes

- The tool never logs in to Naukri and stores no passwords or tokens.
- Everything it saves (job database, reports, logs) stays on your machine in the project folder.
- Never commit `data/`, `output/`, `logs/` or resume files; they are excluded by `.gitignore`.
