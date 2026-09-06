---
tags: [type/report, project/morpheus-wire, security, dependencies]
updated: 2026-09-05
---

# Security dependency compatibility

The isolated upgrade removes all 74 findings from the 2026-09-05 installed-environment audit: Pillow 24, pypdf 41 and Starlette 9. The replacement environment contains 95 packages and reports zero known vulnerabilities. This is the audit result at that time, not a guarantee against undiscovered vulnerabilities.

| Package | Previous installed version | Tested requirement |
| --- | --- | --- |
| FastAPI | 0.115.14 | 0.141.1 |
| Starlette | 0.46.2 | 1.3.1 |
| Pillow | 10.4.0 | 12.3.0 |
| pypdf | 5.9.0 | 6.17.0 |

The requirements pin these exact tested versions. FastAPI's [declared dependencies](https://raw.githubusercontent.com/fastapi/fastapi/0.141.1/pyproject.toml) support the selected Starlette version. [Starlette 1.3.1](https://github.com/Kludex/starlette/releases/tag/1.3.1) enforces form parser limits; [Pillow 12.3.0](https://pillow.readthedocs.io/en/stable/releasenotes/12.3.0.html) includes image/PDF parsing and memory-safety fixes; [pypdf 6.17.0](https://pypdf.readthedocs.io/en/stable/meta/CHANGELOG.html) includes the current PDF security fixes. Later Starlette feature releases were outside this compatibility trial.

Validation used an isolated Python 3.12.13 environment and worktree at `b46fabd6`, retaining every other installed baseline package version. The only added dependency was `annotated-doc==0.0.5`. Neither the shared environment nor live service configuration was changed during the assessment.

- `pip check` passed; a fresh `pip-audit` found zero known vulnerabilities.
- Fifty focused gateway, authentication, upload, image and PDF/output tests passed.
- The full isolated backend suite passed 3,583 tests, skipped nine and failed one existing documentation-link check in 572.22 seconds. That same failure reproduced with the original dependencies against the same source. It was the JSON wikilink already corrected in `fabb965a`; there were no introduced runtime failures.
- All 310 current release `test_ms_*.py` tests passed with the upgraded environment in 144.39 seconds, using the shipped flags and separate test project/log directories.
- The proposed runtime requirements resolved for Linux x86-64 / Python 3.12. This resolution check is not a Linux runtime or live browser test.

Central evidence is under `morpheus-wire/logs/`: `20260905-ms-dependency-{full,current-ms}.{log,xml}`, `20260905-ms-dependency-targeted.xml`, `20260905-ms-dependency-pip-audit.json`, `20260905-ms-dependency-candidate-freeze.txt`, and `20260905-ms-dependency-linux-resolved.txt`. The initial audit is `20260905-ms-pip-audit.json`.

This change needs the normal deployment probe and live authenticated workspace check after installation. No application-code migration was required by the tested dependency versions.
