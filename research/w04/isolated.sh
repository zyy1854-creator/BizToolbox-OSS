#!/usr/bin/env bash
# Lab host only, run as root. Drop privileges before executing any test code.
set -euo pipefail
dir=$(realpath -e "$1")
kind=$2
pages=$3
uid=$(stat -c %u "$dir")
gid=$(stat -c %g "$dir")
[[ "$uid" -ne 0 && "$kind" =~ ^(office|ocr)$ && "$pages" =~ ^(1|10|50)$ ]]
parent=/sys/fs/cgroup/bizoss-w04
[[ $(cat "$parent/cpu.max") == "200000 100000" && $(cat "$parent/memory.max") == 4294967296 ]]
group="$parent/probe-$$"
mkdir "$group"
trap 'rmdir "$group"' EXIT
echo '150000 100000' > "$group/cpu.max"
echo 1342177280 > "$group/memory.max"
echo 64 > "$group/pids.max"
probe=$(realpath -e research/w04/heavy.py)
(
    echo "$BASHPID" > "$group/cgroup.procs"
    if [[ ${4-} == worker ]]; then
        ulimit -v 1048576 -t 90 -f 131072 -n 64 -c 0
    fi
    exec unshare --net -- setpriv --reuid="$uid" --regid="$gid" --clear-groups --no-new-privs \
        env -i PATH=/usr/bin:/bin HOME="$dir" LANG=C.UTF-8 PYTHONPATH="$dir/libs" \
        OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 timeout -k 3 120 bash -c '
            cd "$1"
            if [[ -f ./office.env && "$3" == office ]]; then source ./office.env; fi
            exec python3 -B "$2" "$1" "$3" --pages "$4"
        ' bash "$dir" "$probe" "$kind" "$pages"
)
echo "peak_bytes=$(cat "$group/memory.peak") cpu_us=$(awk '/^usage_usec /{print $2}' "$group/cpu.stat") oom_kills=$(awk '/^oom_kill /{print $2}' "$group/memory.events")"
