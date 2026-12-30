import argparse, json, sys
from pathlib import Path

from .discover import discover


def main():
    parser = argparse.ArgumentParser(prog="castingvote", description="Find the decision your coding agent made for you.")
    parser.add_argument("case", help="folder with REQUEST.md, RULES.md, before.py, app.py, test_app.py")
    parser.add_argument("-o", "--out", help="write the full result as JSON")
    args = parser.parse_args()
    result = discover(args.case, log=lambda m: print("..", m, file=sys.stderr, flush=True))
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    for q in result["questions"]:
        print(f"\nYOUR VOTE ({q['matters']}/5): {q['question']}\n  {q['headline']}\n  built: {q['built']}\n  rival: {q['rival']}\n  moves: {q['sequence']}")
    for d in result["defects"]:
        print(f"\nBREAKS A WRITTEN RULE: {d['rule']}\n  {d['headline']}")
    if not result["questions"] and not result["defects"]:
        print("\nNothing to ask you.")
    for d in result["discarded"]:
        print(f"  dropped: {d['question']} ({d['why']})")
    print(f"  {result['seconds']}s")


main()
