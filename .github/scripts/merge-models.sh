#!/usr/bin/env bash
# 열린 PR마다 main의 모델 변경을 객체 단위로 합쳐 PR 브랜치에 올린다.
# PR에 들어 있는 코드는 실행하지 않는다. 도구는 main의 것을 쓰고(-P), PR에서는 모델 파일만 읽는다.
set -uo pipefail
here=$PWD failed=0
prs=$(gh api "repos/$GITHUB_REPOSITORY/pulls?state=open&base=main&per_page=100" --jq \
  ".[] | select(.head.repo.full_name == \"$GITHUB_REPOSITORY\") | select(\"$ONLY\" == \"\" or .number == (\"$ONLY\" | tonumber)) | [.number, .head.ref] | @tsv") || exit 1
git fetch --quiet origin main || exit 1

while IFS=$'\t' read -r number branch; do
  [ -n "$number" ] || continue
  echo "::group::PR #$number"
  tree=$(mktemp -d) note=$(mktemp)
  if ! git fetch --quiet origin "+refs/heads/$branch:refs/remotes/origin/$branch" ||
     ! git worktree add --quiet --detach "$tree" "refs/remotes/origin/$branch"; then
    failed=1; echo "::endgroup::"; continue
  fi
  before=$(git -C "$tree" rev-parse HEAD)
  message=$(cd "$tree" && PYTHONPATH=$here python -P -m archmerge origin/main)
  code=$?
  echo "$message"
  if [ $code = 0 ] && [ "$(git -C "$tree" rev-parse HEAD)" != "$before" ]; then
    if git -C "$tree" push --quiet origin "HEAD:refs/heads/$branch"; then
      printf '### 🔀 main과 합쳤습니다\n\nmain에 새로 들어온 모델 변경을 이 PR에 합쳐 올렸습니다. 이 브랜치에서 더 작업하려면 먼저 `git pull`을 하세요.\n' > "$note"
      .github/scripts/comment.sh "$number" archmerge "$note" || failed=1
      # Actions가 올린 커밋에는 검사가 저절로 돌지 않으므로 직접 부른다.
      gh workflow run model-check.yml --ref "$branch" -f "pr=$number" || failed=1
      gh workflow run test.yml --ref "$branch" || failed=1
    else
      echo "::notice::PR #$number 브랜치에 그사이 새 커밋이 올라와 이번에는 건너뜁니다. 그 커밋으로 다시 합칩니다."
    fi
  elif [ $code = 0 ]; then
    if git merge-base --is-ancestor origin/main "refs/remotes/origin/$branch"; then
      printf '### ✅ main과 합쳐져 있습니다\n' > "$note"
      .github/scripts/comment.sh "$number" archmerge "$note" only-update || failed=1
    fi
  elif [ $code = 2 ]; then
    {
      printf '### ⚠️ main과 겹쳐 사람이 골라야 합니다\n\n'
      # 모델에 적힌 이름이 서식이나 알림으로 바뀌지 않게 코드 블록에 넣는다.
      printf '````text\n%s\n````\n\n' "${message//\`/\'}"
      printf '이 브랜치에서 `git fetch origin`을 한 뒤 하나를 고르세요. 겹치지 않은 변경은 어느 쪽을 골라도 모두 남습니다.\n\n'
      printf -- '- main대로: `python3 -m archmerge origin/main --prefer main`\n'
      printf -- '- 이 PR대로: `python3 -m archmerge origin/main --prefer pr`\n'
      printf -- '- "합치면 어긋납니다"라고 나온 것은 고르는 것으로 풀리지 않습니다. `archedit`로 이 PR의 모델을 고쳐 자리를 비운 뒤 올리면 다시 합칩니다.\n'
    } > "$note"
    .github/scripts/comment.sh "$number" archmerge "$note" || failed=1
  else
    failed=1
  fi
  git worktree remove --force "$tree"
  echo "::endgroup::"
done <<< "$prs"
exit $failed
