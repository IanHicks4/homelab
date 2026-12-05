#!/usr/bin/env bash
# shellcheck source=tests/backups/fixtures/restic-test-common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/fixtures/restic-test-common.sh"

command -v python3 >/dev/null || fail 'missing required test command: python3'
# The real status writer verifies the published record against the kernel mount
# table independently of the backup script.
use_real_filesystem || exit 0
python3 -IB "$test_dir/fixtures/restic-event-registration.py" "$repo_dir" "$test_root"
