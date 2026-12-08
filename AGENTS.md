# Homelab repository instructions

Start from `main` synchronized with a fast-forward-only pull, preserve existing work, and use a focused task branch. Production access and changes require separate explicit owner approval. The owner retains merge and production acceptance authority. [Codex workflow](docs/codex-workflow.md) · [Change control](docs/change-control.md)

For expressly authorized backup validation, use the two approved SSH aliases and the `codex-runner` identity. Restore temporary changes and keep sanitized runtime evidence outside Git. Escalate material defects, unexpected data loss, boundary concerns, or work outside the approved scope. [Isolated backup lab execution](docs/codex-workflow.md#isolated-backup-lab-execution)
