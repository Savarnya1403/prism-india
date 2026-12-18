#!/usr/bin/env bash
cd "$(dirname "$0")/site" && echo "India Data Atlas → http://localhost:8790" && python3 -m http.server 8790
