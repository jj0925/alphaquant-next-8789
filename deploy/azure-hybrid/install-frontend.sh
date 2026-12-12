#!/usr/bin/env bash
set -euo pipefail

source="$(cd "$(dirname "$0")" && pwd)/web"
destination=/opt/alphaquant/web
test -f "$source/index.html"
install -d -m 755 "$destination"
while IFS= read -r -d '' asset; do
  name="${asset##*/}"
  temporary="$(mktemp "$destination/.$name.XXXXXX")"
  install -m 644 "$asset" "$temporary"
  mv -f -- "$temporary" "$destination/$name"
done < <(find "$source" -maxdepth 1 -type f -print0)
