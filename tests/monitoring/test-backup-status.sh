#!/usr/bin/env bash
set -euo pipefail
test_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd "$test_dir/../.."
python3 -B tests/monitoring/test_backup_status.py
if command -v go >/dev/null; then
    (cd "$test_dir" && go test -v test_backup_notifications_test.go)
else
    printf 'SKIP: go unavailable. Synthetic notification template test is in tests/monitoring/test_backup_notifications_test.go\n'
fi
if command -v promtool >/dev/null; then
    promtool check rules compose/monitoring/rules/backup-status-candidates.rules.yml
    promtool test rules tests/monitoring/backup-status-candidates.test.yml
else
    printf 'SKIP: promtool unavailable. Rule fixtures are in tests/monitoring/backup-status-candidates.test.yml\n'
fi
