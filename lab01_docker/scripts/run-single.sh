#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

docker build -t cloud-lab1-web:1.0 .

if docker container inspect cloud-lab1-single >/dev/null 2>&1; then
  docker stop cloud-lab1-single
  docker rm cloud-lab1-single
fi

docker run -d --name cloud-lab1-single -p 127.0.0.1:8080:8000 cloud-lab1-web:1.0
