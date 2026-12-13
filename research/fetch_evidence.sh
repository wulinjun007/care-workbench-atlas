#!/bin/zsh
set -u
cd /Users/mac/.zcode/workspace/draft-a2f188e8-b43e-4887-90b6-d8665ccc12eb/research
grep -v '^#' candidates.txt | grep -v '^$' | while read -r R; do
  S=$(echo "$R" | tr '/' '__')
  echo "$R" > "evidence/raw/$S.repo"
  gh api "repos/$R" > "evidence/raw/$S.meta.json" 2>/dev/null
  gh api "repos/$R/releases/latest" > "evidence/raw/$S.release.json" 2>/dev/null || rm -f "evidence/raw/$S.release.json"
  gh api "repos/$R/commits?per_page=1" --jq '.[0].sha' > "evidence/raw/$S.head" 2>/dev/null
  gh api "repos/$R/readme" --jq .content 2>/dev/null | base64 -d > "evidence/readme/$S.md" 2>/dev/null || : > "evidence/readme/$S.md"
  BR=$(python3 -I -c "import json;print(json.load(open('evidence/raw/$S.meta.json')).get('default_branch','main'))" 2>/dev/null)
  gh api "repos/$R/git/trees/$BR?recursive=1" --jq '.tree[] | select(.type=="blob") | .path' > "evidence/tree/$S.txt" 2>/dev/null
  printf '%s ' "$R"
done
echo; echo DONE
