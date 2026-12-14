# Security and code-quality tooling

This app has two layers of automated checks:

- **Pre-commit**: a fast local gate, configured in `.pre-commit-config.yaml`. CI runs it too, in `linter.yml`.
- **CI**: GitHub Actions in `.github/workflows/`, which block merges:

| Workflow       | Job                         | Blocks on                                                       |
| -------------- | --------------------------- | --------------------------------------------------------------- |
| `linter.yml`   | Pre-commit                  | any hook failure                                                |
| `linter.yml`   | Frappe Semgrep Rules        | any Frappe rule finding                                         |
| `linter.yml`   | Vulnerable Dependency Check | a known-vulnerable dependency (pip-audit)                       |
| `security.yml` | Semgrep (full repo)         | `ERROR` (high) severity findings                                |
| `security.yml` | Bandit (Python)             | medium severity and above                                       |
| `security.yml` | gitleaks (full history)     | any secret in any commit                                        |
| `security.yml` | ESLint security             | rules set to `error` in `eslint.security.config.mjs`            |
| `ci.yml`       | Server                      | failing unit tests                                              |

`security.yml` runs on every pull request, on pushes to `develop` and `main`, every Monday at 03:00 UTC (to pick up new rules against unchanged code) and on demand (*Actions → Security → Run workflow*).

To make these checks block merges, add these jobs as **required status checks** in the branch protection rules for `develop` and `main`.

---

## What each tool checks

### Pre-commit hooks

| Hook                                          | Checks                                                                    |
| --------------------------------------------- | ------------------------------------------------------------------------- |
| `check-added-large-files`                     | files over 1 MB (dumps, backups, binaries) being committed                |
| `check-merge-conflict`                        | leftover `<<<<<<<` / `>>>>>>>` markers                                    |
| `detect-private-key`                          | PEM/SSH private keys                                                      |
| `check-yaml` / `check-json` / `check-toml`    | files that do not parse (DocType JSON, workflows, `pyproject.toml`)       |
| `check-ast` / `debug-statements`              | Python that does not parse; leftover `breakpoint()` / `pdb`               |
| `end-of-file-fixer` / `trailing-whitespace`   | whitespace hygiene (auto-fixed)                                           |
| `ruff-check --fix`                            | Python lint, described below (safe fixes are applied automatically)       |
| `gitleaks`                                    | secrets (API keys, tokens, passwords) in the **staged** changes           |
| `eslint`                                      | general JS lint using `.eslintrc`                                         |

### Ruff (Python lint)

Configured in `pyproject.toml` under `[tool.ruff]`, following Frappe conventions: tab indentation and line length 110. Ruff here only lints; it does not reformat code. Enabled rule sets:

| Code  | Rule set                  | Catches                                                       |
| ----- | ------------------------- | ------------------------------------------------------------- |
| `F`   | pyflakes                  | undefined names, unused variables, redefinitions              |
| `E/W` | pycodestyle               | style errors and warnings (tab and line-length rules ignored) |
| `I`   | isort                     | import order                                                  |
| `B`   | flake8-bugbear            | likely bugs (mutable defaults, `except:` misuse, …)           |
| `UP`  | pyupgrade                 | outdated syntax for Python 3.10+                              |
| `SIM` | flake8-simplify           | needlessly complex code                                       |
| `C90` | McCabe                    | functions with cyclomatic complexity above **15**             |
| `RUF` | ruff-specific             | misc. correctness checks                                      |

### Semgrep (`security.yml`)

A full-repo scan with the registry rule packs `p/python`, `p/owasp-top-ten`, `p/security-audit` and `p/javascript`. These cover injection (SQL, command, template), unsafe deserialisation, weak crypto, SSRF, insecure TLS, XSS sinks in JS, and GitHub Actions/Dependabot misconfiguration.

Semgrep severities map to `ERROR` = high, `WARNING` = medium and `INFO` = low. Only `ERROR` fails the job. Every finding is printed in the log and saved as the `semgrep-report` artifact (SARIF).

The Frappe-specific rules (`frappe/semgrep-rules`, e.g. `frappe.db.sql` with string formatting, or whitelisted methods without permission checks) run separately in `linter.yml`.

### Bandit (`security.yml`)

Python security linter run on `jalipartners/`, excluding tests (`jalipartners/tests/` and every `test_*.py`). It finds `subprocess` with `shell=True`, `eval`/`exec`, `pickle`/`yaml.load`, hard-coded passwords, `requests` with `verify=False`, weak hashes, and similar issues.

The job fails on **medium severity and above**. Low findings are reported but do not block. The full report is saved as the `bandit-report` artifact.

### gitleaks (`security.yml` and pre-commit)

gitleaks scans for secrets using its default rule set plus the project allowlist in `.gitleaks.toml`.

- The pre-commit hook scans only what you are committing.
- The CI job scans the **entire git history**. A secret that was committed and later deleted is still a leak.

### ESLint security (`security.yml`)

Runs ESLint 9 with `eslint-plugin-security` over the client scripts in `jalipartners/**/*.js`, using `eslint.security.config.mjs`. This config is separate from `.eslintrc`, which handles general linting.

- **`error`, which blocks**: `eval`/`new Function`/implied eval, `javascript:` URLs, eval with an expression, non-literal `require`, ReDoS-prone regexes, Trojan Source bidi characters, disabled mustache escaping, insecure random bytes, unsafe `Buffer` use.
- **`warn`, reported only**: non-literal `RegExp`, possible timing attacks, `child_process`, non-literal fs paths.
- **off**: `detect-object-injection`, which flags every `frm.doc[fieldname]` in Frappe form code.

---

## Running the tools locally

One-time setup:

```bash
pip install pre-commit ruff "bandit[toml]" semgrep   # or: pipx install …
brew install gitleaks                                 # macOS; see github.com/gitleaks/gitleaks for others
pre-commit install                                    # runs the hooks on every git commit
```

| Tool            | Command (from the repo root)                                                                                                     |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| all hooks       | `pre-commit run --all-files`                                                                                                     |
| ruff            | `ruff check jalipartners` (add `--fix` to apply safe fixes)                                                                       |
| Semgrep         | `semgrep scan --metrics=off --config p/python --config p/owasp-top-ten --config p/security-audit --config p/javascript`          |
| Semgrep (gate)  | the same command plus `--error --severity ERROR`                                                                                 |
| Bandit          | `bandit -c pyproject.toml -r jalipartners -x '*/test_*.py,jalipartners/tests' --severity-level medium`                           |
| gitleaks        | `gitleaks git . --config .gitleaks.toml -v` (history) or `gitleaks dir . --config .gitleaks.toml -v` (working tree)              |
| ESLint security | `npm install --no-save --no-package-lock eslint@9.39.1 eslint-plugin-security@3.0.1 && npx eslint -c eslint.security.config.mjs jalipartners` |

CI pins its tool versions in the `env:` block of `security.yml`. Use the same versions locally if your results differ from CI.

---

## Reading the results

- **Semgrep** prints a rule id (e.g. `python.lang.security.audit.formatted-sql-query`), the file and line, the message and a reference link. The rule id is what you need to suppress it. Search the id at semgrep.dev/r to see the rule.
- **Bandit** prints `Issue: [B602:subprocess_popen_with_shell_equals_true]`, then `Severity` / `Confidence` and the location. The `Bxxx` code is the test id, documented at bandit.readthedocs.io.
- **gitleaks** prints `RuleID`, `File`, `Line`, `Commit` and a `Fingerprint`. In CI the secret itself is redacted.
- **ESLint** prints `line:col severity message rule-id`.
- **ruff** prints `CODE message` with a fix suggestion. `[*]` means `--fix` can apply it.

### Triage

Classify every finding as one of:

1. **Fix now.** Required for high/critical findings, and anything that blocks CI.
2. **Fix later.** A real issue that does not block. Open a GitHub issue labelled `security` with the rule id, location and proposed fix.
3. **False positive.** Suppress it inline with a justification, as described below.

If a real secret is found, **rotate it first**. Removing it from the code does not remove it from git history.

---

## Suppressing a false positive

Suppress on the exact line, name the specific rule, and add a one-line justification. Never use a blanket suppression without a rule id.

**Semgrep**

```python
frappe.db.sql(query, values)  # nosemgrep: python.lang.security.audit.formatted-sql-query -- query is a constant; values are parameterised
```

**Bandit**

```python
# Display-only report number for the Huza receipt; not a token or secret.
"report_number": str(random.randint(100000, 999999999)),  # nosec B311
```

**gitleaks**: add `# gitleaks:allow` at the end of the line. JSON files, such as DocType definitions, cannot hold comments, so add a narrowly scoped allowlist entry with a `description` to `.gitleaks.toml` instead. Do not use `.gitleaksignore` for anything that might be a real secret.

**ESLint**

```js
// eslint-disable-next-line security/detect-non-literal-regexp -- pattern is built from a fixed list of field names
const re = new RegExp(fields.join("|"));
```

Unused `eslint-disable` comments are reported as errors, so stale suppressions get cleaned up.

**ruff**: `# noqa: B008` with the code. Change `pyproject.toml` only if the rule should be off everywhere.

Reviewers should treat a new suppression like code. The justification must hold up.

---

## Baseline (December 2026)

The baseline was taken with the same tools, versions and rule packs as CI, before any tool was set to block merges.

| Tool / finding | Count | Classification | Action |
| --- | --- | --- | --- |
| Semgrep `github-actions-mutable-action-tag` (WARNING) | 12 | fix now | All actions pinned to commit SHAs. Dependabot (`.github/dependabot.yml`, 7-day cooldown) keeps them updated. |
| Semgrep `dependabot-missing-cooldown` (MEDIUM, raised on the new Dependabot config) | 1 | fix now | Added `cooldown.default-days: 7`. |
| Bandit B311 `random` in `huza_ebm.py` (LOW) | 1 | false positive | The receipt report number is not security-sensitive. Suppressed with `# nosec B311`. |
| Bandit B105 hard-coded password in `test_vat_annexure_company.py` (LOW) | 2 | out of scope | Test fixture. Tests are excluded from Bandit. |
| gitleaks `generic-api-key` in `vat_annexure_settings.json` (current tree and commit `f28f231`) | 1 | false positive | `column_break_1` is a Frappe layout fieldname next to `api_token`. Allowlisted in `.gitleaks.toml`. |
| ESLint security | 0 | – | – |
| ruff (with SIM and C90 added) | 16 | fix now | Auto-fixed: missing final newlines, import order, one `if` merge. Unused unpacked variable renamed to `_columns`. Highest function complexity is below 10. |
| **High / critical (any tool)** | **0** | – | – |

There are no "fix later" items from this baseline, so no follow-up issues are needed.
