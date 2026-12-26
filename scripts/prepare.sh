#!/usr/bin/env bash
set -euo pipefail
tag=${1:-$(jq -r .tag upstream.json)}
commit=${2:-$(jq -r .commit upstream.json)}
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ && $commit =~ ^[0-9a-f]{40}$ ]]
git init -q upstream
git -C upstream fetch --no-tags --depth=1 https://github.com/fatedier/frp.git "refs/tags/$tag"
test "$(git -C upstream rev-parse 'FETCH_HEAD^{commit}')" = "$commit"
git -C upstream checkout --detach "$commit"
diff -u patches/series <(cd patches && printf '%s\n' *.patch | LC_ALL=C sort)
while IFS= read -r patch; do
  [[ $patch =~ ^[0-9]{4}-[a-z0-9-]+\.patch$ ]]
  echo "Applying $patch"
  git -C upstream apply --index --whitespace=error "../patches/$patch"
done < patches/series
git -C upstream diff --cached --check
git -C upstream diff --cached --stat
