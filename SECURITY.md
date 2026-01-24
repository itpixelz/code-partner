# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |

## Reporting a Vulnerability

We take security seriously. If you discover a security vulnerability in Code Partner, please report it responsibly.

### How to Report

1. **Do NOT** open a public GitHub issue for security vulnerabilities
2. Email your findings to the maintainers (see GitHub profile for contact)
3. Include as much detail as possible:
   - Description of the vulnerability
   - Steps to reproduce
   - Potential impact
   - Suggested fix (if any)

### What to Expect

- Acknowledgment of your report within 48 hours
- Regular updates on progress
- Credit in the security advisory (unless you prefer to remain anonymous)

### Scope

The following are in scope for security reports:

- Code execution vulnerabilities
- Authentication/authorization bypasses
- Data exposure issues
- Injection vulnerabilities (command, SQL, etc.)
- Path traversal vulnerabilities

### Out of Scope

- Issues in dependencies (report to the dependency maintainer)
- Issues requiring physical access
- Social engineering attacks
- Denial of service attacks

## Security Features

Code Partner includes several built-in security features:

### Safety Guards

- **Dangerous Command Blocking**: Patterns like `rm -rf /`, `curl | sh`, `eval()` are blocked
- **Protected Files**: Files matching `.env*`, `*secrets*`, `*.key`, `*.pem` are protected
- **SQL Injection Detection**: Dangerous SQL patterns are flagged

### Scope Enforcement

- Tasks can only modify files within their defined scope
- Out-of-scope modifications are automatically reverted
- Git diff verification ensures changes stay within bounds

### Night Mode

- Time-based restrictions limit task types during off-hours
- Only safe task types (test, docs) allowed during night mode
- Reduces risk from unattended automation

### Best Practices

When using Code Partner:

1. **Review tasks before running**: Use `--dry-run` to preview
2. **Limit scope**: Define narrow file/directory scopes
3. **Use safe-auto sparingly**: Prefer `needs-review` for sensitive tasks
4. **Monitor execution**: Use the dashboard for real-time monitoring
5. **Keep backups**: Ensure git commits before automated runs

## Disclosure Policy

We follow responsible disclosure:

1. Reporter contacts us privately
2. We confirm and assess the vulnerability
3. We develop and test a fix
4. We release the fix and publish a security advisory
5. Reporter is credited (with permission)

Thank you for helping keep Code Partner secure!
