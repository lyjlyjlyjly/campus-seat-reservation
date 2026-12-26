#!/usr/bin/env bash
# Install as the service user. No sudo, global packages or database changes.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
env_name=${1:?usage: bootstrap.sh test|production PORT [M2_TIMEOUT_HOURS]}
port=${2:?missing loopback port}
hours=${3:-}
[[ $env_name == test || $env_name == production ]] || exit 2
[[ $port =~ ^[1-9][0-9]{3,4}$ && $port -ge 1024 && $port -le 65535 ]] || exit 2
[[ -z $hours || $hours =~ ^[1-9][0-9]{0,5}$ ]] || exit 2
python3 -c 'import venv, ensurepip, tarfile; assert hasattr(tarfile, "data_filter")'
systemctl --user show-environment >/dev/null
if [[ $(loginctl show-user "$(id -un)" -p Linger --value) != yes ]]; then
    if [[ $env_name != test || ${CAMPUS_EPHEMERAL_TEST:-0} != 1 ]]; then
        echo 'Persistent deployment requires user linger. Ask the administrator to enable it.' >&2
        exit 1
    fi
    echo 'Temporary test only: services can stop after the last login session ends.' >&2
fi
name=campus-seat-$env_name
base=$HOME/.local/share/$name
units=$HOME/.config/systemd/user
mkdir -p "$base"/{releases,backups} "$units"
exec 9>"$base/deploy.lock"
flock -n 9
if [[ -e $base/app.env ]]; then
    grep -Fxq "CAMPUS_M1_BASE_URL=http://127.0.0.1:$port" "$base/app.env"
    grep -Fxq "M2_APPROVAL_TIMEOUT_HOURS=$hours" "$base/app.env"
else
    python3 - "$base" "$port" "$hours" <<'PY'
import secrets, socket, sys
from pathlib import Path
base, port, hours = sys.argv[1:]
with socket.socket() as sock:
    sock.bind(("127.0.0.1", int(port)))
with (Path(base) / "app.env").open("x") as f:
    print(f"CAMPUS_DATABASE_PATH={base}/campus.sqlite3", file=f)
    print(f"CAMPUS_M1_BASE_URL=http://127.0.0.1:{port}", file=f)
    print(f"M2_APPROVAL_TIMEOUT_HOURS={hours}", file=f)
    for name in ("CHECK_IN_SECRET", "INTERNAL_TOKEN", "MAINTENANCE_TOKEN"):
        print(f"CAMPUS_M1_{name}={secrets.token_urlsafe(32)}", file=f)
PY
fi
install -m 700 scripts/receive.py "$base/receive.py"
template=deploy/systemd/user/campus-seat
service() {
    local role=$1 command=$2 type=simple restart=on-failure
    if [[ $role == m2 || $role == m3 ]]; then
        type=oneshot
        restart=no
        sed -e "s/@ENV@/$env_name/g" -e "s/@ROLE@/$role/g" \
            "$template.timer" > "$units/$name-$role.timer"
    fi
    sed -e "s/@ENV@/$env_name/g" -e "s/@ROLE@/$role/g" -e "s/@TYPE@/$type/g" \
        -e "s/@RESTART@/$restart/g" -e "s/@COMMAND@/$command/g" \
        "$template.service" > "$units/$name-$role.service"
}
service web "uvicorn app.main:app --host 127.0.0.1 --port $port"
if [[ -n $hours ]]; then
    service m1 'app.m1.attendance_cli watch --interval 30'
    service m2 app.m2.expiration_cli
    service m3 app.m3.escalation_cli
fi
systemctl --user daemon-reload
echo "Installed $name on loopback port $port."
