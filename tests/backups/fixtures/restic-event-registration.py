"""Connect the actual backup entry point to the launcher parser and status writer."""

import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys


repo, scratch = map(Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location("backup_launcher", repo / "scripts/deployment/backup-launcher.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)

records = Path(os.environ["LR_STATUS_ROOT"])
config = json.loads((repo / "configs/monitoring/backup-status.example.json").read_text())
config["workloads"]["restic"] = {"enabled": True, "destination": {
    "mount": os.environ["LR_REPOSITORY_MOUNT"], "source": os.environ["LR_REPOSITORY_DEVICE"],
    "root": str(records), "fstype": "ext4", "repository_id": os.environ["LR_REPOSITORY_ID"],
}}
config_file = scratch / "event-monitoring.json"
config_file.write_text(json.dumps(config))
status_dir = scratch / "event-status"
status_dir.mkdir(mode=0o700)

status_cmd = [sys.executable, "-B", str(repo / "scripts/monitoring/backup-status.py"),
              "--config", str(config_file), "--state-dir", str(status_dir)]
code, token = launcher.status_call(status_cmd, ["start", "restic", "--operation", "backup",
                                                "--timeout-seconds", "60"], ())
assert code == 0 and token, "status writer did not start the fixture attempt"

result = subprocess.run([str(repo / "scripts/backups/backup-restic.sh")], capture_output=True, timeout=30)
assert result.returncode == 0, "actual backup entry point failed"
assert result.stdout == b"", "stdout cannot substitute for the stderr event"
events = launcher.Events("restic", "backup")
launcher.drain(io.BytesIO(result.stderr), events)
publication = events.publication()
assert publication is not None, "launcher parser did not recognize exactly one valid stderr event"
recovery_id, _ = publication
assert result.stderr == f"job=restic outcome=validated recovery_id={recovery_id} retryable=no\n".encode(), (
    "unexpected stderr output in addition to the validation event"
)
point = records / recovery_id
assert (point / ".complete").is_dir() and list(records.iterdir()) == [point], (
    "the validation event does not identify the actual completed recovery set"
)
snapshot = json.loads((point / "snapshot.json").read_text())

pending = {"token": token, "finish": ["--outcome", launcher.attempt_outcome(result.returncode, events),
                                    "--exit-code", str(result.returncode), "--destination", "verified"],
           "publication": publication}
assert launcher.finish_attempt(status_cmd, pending, (), status_dir, "restic", "backup", "restic")
status = json.loads((status_dir / "restic.json").read_text())
attempt, recovery = status["attempts"]["backup"], status["recovery"]
assert attempt["exit_code"] == 0 and attempt["outcome"] == "success"
assert recovery is not None, "successful exit did not register the exact recovery point"
assert recovery["id"] == recovery_id and recovery["attempt_id"] == token
assert recovery["snapshot_id"] == snapshot["snapshot_id"] and recovery["capture_at"] > 0
print("PASS: actual Restic entry point published to stderr and launcher registered the exact recovery point")
