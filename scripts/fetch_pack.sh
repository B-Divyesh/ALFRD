#!/usr/bin/env bash
# Download the Keane & Keith synthetic data pack (CC BY 4.0, "Keane & Keith synthetic data, Alfrd") into data/pack.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/_dl
gh release download v1.0 -R 1337Xcode/alfrd-keane-keith-pack -p 'keane-keith-pack-full.zip' -D data/_dl --clobber
rm -rf data/pack && mkdir -p data/pack && unzip -q data/_dl/keane-keith-pack-full.zip -d data/pack
echo "pack ready in data/pack"
