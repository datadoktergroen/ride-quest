#!/bin/sh
# Builds dist/Ride Quest.app. Pass --install to copy it to /Applications.
set -e
cd "$(dirname "$0")/.."
.venv/bin/python -m PyInstaller --noconfirm --clean \
  --distpath dist --workpath build packaging/RideQuest.spec
echo "Built: dist/Ride Quest.app"
if [ "$1" = "--install" ]; then
  rm -rf "/Applications/Ride Quest.app"
  cp -R "dist/Ride Quest.app" /Applications/
  echo "Installed: /Applications/Ride Quest.app"
fi
