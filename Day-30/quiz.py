"""Interactive scorer for the Day 30 practice exam (standard library only)."""
import argparse
import json
import random
from pathlib import Path


def load(domain):
    folder = Path(__file__).resolve().parent / "questions"
    numbers = [domain] if domain else [1, 2, 3, 4]
    items = []
    for number in numbers:
        items += json.loads((folder / f"domain{number}.json").read_text(encoding="utf-8"))
    return items


def ask(question, position, total):
    print(f"\n[{position}/{total}] Q{question['id']} (Domain {question['domain']})")
    print(question["question"])
    for letter, text in question["options"].items():
        print(f"  {letter}. {text}")
    count = len(question["answer"])
    while True:
        raw = input(f"Choose {count} (e.g. {'A' if count == 1 else 'AC'}), or Q to finish: ")
        letters = set(raw.upper().replace(",", "").replace(" ", ""))
        if letters == {"Q"}:
            return None
        if len(letters) == count and letters <= set(question["options"]):
            return letters
        print("Invalid selection.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", type=int, choices=[1, 2, 3, 4])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--shuffle", action="store_true")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    questions = load(args.domain)
    if args.shuffle:
        random.shuffle(questions)
    questions = questions[: args.limit]
    scores, missed, answered = {}, [], 0
    try:
        for position, question in enumerate(questions, 1):
            chosen = ask(question, position, len(questions))
            if chosen is None:
                break
            answered += 1
            tally = scores.setdefault(question["domain"], [0, 0])
            tally[1] += 1
            if chosen == set(question["answer"]):
                tally[0] += 1
            else:
                missed.append((question, chosen))
    except (KeyboardInterrupt, EOFError):
        print()

    if not answered:
        print("No questions answered.")
        return
    correct = sum(t[0] for t in scores.values())
    print(f"\nScore: {correct}/{answered} ({100 * correct / answered:.1f}%)")
    for domain, (right, total) in sorted(scores.items()):
        print(f"  Domain {domain}: {right}/{total} ({100 * right / total:.1f}%)")
    print("This raw percentage is not the AWS scaled score.")
    for question, chosen in missed:
        print(f"\nQ{question['id']}: {question['question']}")
        print(f"Yours: {''.join(sorted(chosen))}  Correct: {''.join(question['answer'])}")
        for letter, why in question["explanations"].items():
            print(f"  {letter}: {why}")


if __name__ == "__main__":
    main()
