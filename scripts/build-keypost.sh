#!/bin/bash
# keypost.swift をビルドして ~/bin_gui/keypost に置く（Pro で実行）
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "$HOME/bin_gui"
swiftc -O keypost.swift -o "$HOME/bin_gui/keypost"
echo "built: $HOME/bin_gui/keypost"
