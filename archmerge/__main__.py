"""지금 브랜치에 main을 합친다: python -m archmerge origin/main

겹치면 무엇이 겹쳤는지 알려 주고 2로 끝난다. 그때 --prefer main이나 --prefer pr로 겹친 값만 어느 쪽을 쓸지 고른다.
"""
import argparse
import sys

from .repo import pull

parser = argparse.ArgumentParser(prog="archmerge", description=__doc__)
parser.add_argument("ref")
parser.add_argument("--prefer", choices=("main", "pr"))
args = parser.parse_args()
outcome = pull(args.ref, args.prefer)
print({"current": "같은 모델을 함께 고친 것이 없어 합칠 필요가 없습니다.", "merged": f"합쳤습니다: {outcome.message}"}
      .get(outcome.status, outcome.message))
sys.exit(2 if outcome.status == "conflict" else 0)
