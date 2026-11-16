# Security Policy

## Supported Versions

Security fixes are provided for the latest code on the `main` branch. Older
commits and releases may not receive security updates.

## Reporting a Vulnerability

Please report suspected vulnerabilities privately through the repository’s
**Security** tab using **Report a vulnerability** (GitHub Private Vulnerability
Reporting), if that option is available. Do not report vulnerabilities in a
public issue.

Include:

- Affected version or commit
- Steps to reproduce and the expected security impact
- Any safe proof of concept that does not access other people’s data

Please do not include passwords, API keys, personal documents, chat exports, or
other private data in a report.

The maintainers will review reports and follow up through GitHub. Please allow
time for investigation and a fix before publicly disclosing the issue.

## Running Diya on a private network

Diya uses HTTP Basic authentication. Keep the API bound to `127.0.0.1` unless
you need a phone or another trusted device to connect. The phone-access option
in `run_diya.bat` listens on the laptop's network interfaces; use it only on a
trusted private network and restrict port 8400 to the Private firewall profile
and local subnet. Basic authentication over plain HTTP does not encrypt credentials or
conversation data. For remote access, use an HTTPS-protected connection such as
Tailscale Serve, and do not expose port 8400 directly to the public internet.

The API adds browser security headers, including a Content Security Policy,
frame restrictions, MIME sniffing protection, a restrictive referrer policy,
and microphone-only media permission for the same origin. These headers do not
replace HTTPS when traffic leaves the local computer.
