# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.2.x` | Yes |
| `0.1.x` | No |

## Reporting a Vulnerability

If you discover a security vulnerability in `eng-guardrails`, please do **not** open a public issue.

1. Use **GitHub Security Advisories** ("Report a vulnerability" in the repository Security tab) to submit a private report.
2. Include reproduction steps, affected version/tag, and potential impact.
3. Maintainers aim to acknowledge reports within 72 hours and provide a remediation timeline or patch for supported versions.

## Security Model

`eng-guardrails` runs target-repository Python tooling via subprocesses pointed at the host repository's virtual environment (`ToolchainEnv.python_bin`) and does not require repository secrets for standard execution.
