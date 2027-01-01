#!/usr/bin/env bash
# Assemble la page web dans _site/ : docs/index.html et le guide du plugin (une seule source)
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf _site
mkdir -p _site
cp docs/index.html _site/
cp -r bornage_flow/aide _site/guide
cp bornage_flow/icon.svg _site/
echo "_site/index.html"
