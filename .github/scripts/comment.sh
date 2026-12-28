#!/usr/bin/env bash
# PR에 표식이 붙은 댓글 하나를 두고 고쳐 쓴다.
# comment.sh <PR 번호> <표식> <본문 파일> [only-update]: only-update면 이미 있을 때만 고친다.
set -euo pipefail
number=$1 marker="<!-- $2 -->" body=$3 mode=${4:-}
# 같은 내용을 되풀이해 고치지 않는다.
found=$(gh api "repos/$GITHUB_REPOSITORY/issues/$number/comments" --paginate --jq \
  ".[] | select(.user.login == \"github-actions[bot]\" and (.body | startswith(\"$marker\"))) | [.id, (.body | @base64)] | @tsv" | head -n 1)
id=${found%%$'\t'*}
file=$(mktemp)
{ echo "$marker"; cat "$body"; } > "$file"
if [ -n "$id" ] && [ "$(base64 -d <<< "${found#*$'\t'}")" = "$(cat "$file")" ]; then
  exit 0
elif [ -n "$id" ]; then
  gh api -X PATCH "repos/$GITHUB_REPOSITORY/issues/comments/$id" -F "body=@$file" --silent
elif [ "$mode" != only-update ]; then
  gh api "repos/$GITHUB_REPOSITORY/issues/$number/comments" -F "body=@$file" --silent
fi
