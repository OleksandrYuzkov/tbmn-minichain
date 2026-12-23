#!/usr/bin/env bash
# Перевірка мережі з п'яти вузлів у Docker (після docker compose up --build -d)
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD" PYTHONIOENCODING=utf-8
WD="results/docker_wallets_$(date +%s)"
mkdir -p "$WD"
c() { echo "\$ minichain --node $1 ${*:2}"; (cd "$WD" && python -m minichain.cli --node "http://127.0.0.1:$1" "${@:2}"); }
echo '$ docker compose ps'
docker compose ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}'
(cd "$WD" && python -m minichain.cli wallet carol > /dev/null && python -m minichain.cli wallet dave)
c 6001 mine carol
sleep 1
c 6003 send carol dave 10 --fee 1
sleep 1
c 6005 mine carol
sleep 2
for p in 6001 6002 6003 6004 6005; do c "$p" status; done
c 6002 balance "$(cd "$WD" && python -c "import json;print(json.load(open('wallets/dave.json'))['address'])")"
c 6004 validate
