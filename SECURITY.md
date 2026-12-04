# Security policy

## Supported versions

Only the latest release on the `main` branch gets security fixes.

## Reporting a vulnerability

Please report vulnerabilities **privately** through GitHub:
[Report a vulnerability](https://github.com/nishankk18/streamclipper/security/advisories/new)
(Security tab → "Report a vulnerability").

Please include what is affected, steps to reproduce, and the impact you expect.
Don't open a public issue or pull request for security problems.

You can expect an acknowledgement within 7 days. Once a fix is ready, we publish a
GitHub security advisory and credit you unless you'd rather stay anonymous.

## Handling secrets

streamclipper reads your Gemini API key from the OpenShorts `.env` file and never
writes it anywhere else. Keep `.env`, `streamclipper.toml`, cookies and the `posting/`
folder out of version control; the repository's `.gitignore` already excludes them.
