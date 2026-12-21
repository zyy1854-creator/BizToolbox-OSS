#!/usr/bin/env bash
# Uses only the disposable CI fixtures created by W01, W06 and W07.
set -euo pipefail
[[ ${BIZ_E2E_TEST:-} == disposable && ${COMPOSE_PROJECT_NAME:-} == biz-oss-ci-* ]]
: "${BIZ_E2E_PASSWORD:?missing fixture password}"
root="$PWD"
work="$(mktemp -d)"
project="${COMPOSE_PROJECT_NAME}-restore"
docker compose stop web api worker maintenance
docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U biz_oss -d biz_oss <<'SQL'
UPDATE settings SET software=true,sharing=true,retention_minutes=42;
UPDATE software_releases SET enabled=true;
INSERT INTO jobs(id,owner_id,request_id,processor,version)
SELECT gen_random_uuid(),id,gen_random_uuid(),'image-to-pdf','1' FROM users WHERE username='manager';
SQL
python3 scripts/ops.py backup -p "$COMPOSE_PROJECT_NAME" "$work/snapshot"
python3 scripts/ops.py export -p "$COMPOSE_PROJECT_NAME" "$work/kit"
cd "$work/kit"
unset COMPOSE_ENV_FILES COMPOSE_FILE
python3 scripts/ops.py import . --sha256 "$(sha256sum checksums.json | cut -d' ' -f1)"
python3 scripts/configure.py
source_hash="$(sha256sum ../snapshot/checksums.json | cut -d' ' -f1)"
python3 scripts/ops.py restore -p "$project" ../snapshot --sha256 "$source_hash"
trap 'docker compose -p "$project" down --volumes' EXIT
if python3 scripts/ops.py restore -p "$project" ../snapshot --sha256 "$source_hash"; then
  echo 'Unexpected overwrite of existing project' >&2
  exit 1
fi
docker compose -p "$project" up -d --no-build --pull never --wait
docker compose -p "$project" stop -t 10 postgres
docker compose -p "$project" exec -T api python - <<'PY'
import json
from urllib.request import urlopen
from urllib.error import HTTPError
health='http://127.0.0.1:8000/api/health'
assert json.load(urlopen(health+'/live',timeout=10))['api']=='ok'
try:
    urlopen(health,timeout=10)
except HTTPError as exc:
    assert exc.code==503 and json.load(exc)['database']=='unavailable'
else:
    raise AssertionError('Unexpected database readiness')
print('API alive and database unavailable')
PY
docker compose -p "$project" start postgres
docker compose -p "$project" exec -T api python - <<'PY'
import json,time
from urllib.request import urlopen
for _ in range(25):
    try:
        with urlopen('http://127.0.0.1:8000/api/health',timeout=6) as res:
            state=json.load(res)
            if all(state.get(k)=='ok' for k in ['database','worker','maintenance','api']):
                print('Database reconnected', state)
                break
    except OSError:
        pass
    time.sleep(1)
else:
    raise AssertionError('Recovery timeout')
PY
node --env-file=.env "$root/frontend/tests/w08.cjs"
