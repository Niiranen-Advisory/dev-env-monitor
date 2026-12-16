#!/usr/bin/env bash
# Build the flow JSON from the generator and pack the unmanaged solution zip into dist/.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 build/build_flow.py
version=$(grep -oP '(?<=<Version>)[^<]+' src/DevEnvMonitor/Other/Solution.xml)
mkdir -p dist
out="dist/DevEnvMonitor_${version//./_}.zip"
pac solution pack --zipfile "$out" --folder src/DevEnvMonitor --packagetype Unmanaged
echo "Packed $out"
