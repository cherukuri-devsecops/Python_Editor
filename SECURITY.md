# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| latest  | :white_check_mark: |

## Reporting a Vulnerability

If you discover a security vulnerability in Python Runner, please report it responsibly:

1. **Do NOT** open a public GitHub issue.
2. Email the maintainer directly with details of the vulnerability.
3. Include steps to reproduce the issue.
4. You can expect an initial response within 48 hours.

## Security Measures

- Google OAuth 2.0 authentication required for all access
- Non-root container execution
- Per-user sandboxed Python virtual environments
- Session timeout enforcement (2 minutes idle)
- CSRF protection on all form submissions
- Secure cookie flags (HttpOnly, SameSite)
- Network policies restricting pod-to-pod communication
- Code execution timeout limits
