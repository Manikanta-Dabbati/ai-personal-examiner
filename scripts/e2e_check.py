"""End-to-end smoke test for the AI Personal Examiner.

Drives a complete exam flow against a running server and prints what the
examiner does at each step, so the memory/difficulty/anti-repetition
behavior is visible.

Usage:
    python scripts/e2e_check.py [base_url] [name] [topic] [difficulty]

Defaults: http://127.0.0.1:8124  Rupa  python  easy
"""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8124"
NAME = sys.argv[2] if len(sys.argv) > 2 else "Rupa"
TOPIC = sys.argv[3] if len(sys.argv) > 3 else "python"
DIFFICULTY = sys.argv[4] if len(sys.argv) > 4 else "easy"


def call(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read())


def answer_for(question_text: str, good: bool) -> str:
    """Mock-mode evaluator scores by keyword overlap; build answers accordingly."""
    if not good:
        return "I am not sure about this topic at all."
    words = [w for w in "".join(c if c.isalnum() else " " for c in question_text.lower()).split() if len(w) > 3]
    seen, keywords = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            keywords.append(w)
    return (
        "Here is my answer. " + " ".join(keywords[:14]) +
        " For example, this works because of how the concept behaves in practice, "
        "with trade-offs between readability and performance to consider."
    )


def main() -> None:
    print(f"=== Starting exam: {NAME} / {TOPIC} / {DIFFICULTY} ===")
    start = call("POST", "/exam/start", {"name": NAME, "topic": TOPIC, "difficulty": DIFFICULTY})
    print(f"user_id={start['user_id']} session_id={start['session_id']} mode={start['examiner_mode']}")

    user_id, session_id = start["user_id"], start["session_id"]
    question = start["question"]

    # Scenario: strong performance for the first 3 answers, then weak (OOP-style drop).
    for step in range(1, 20):
        good = step <= 3
        print(f"\n--- Q{question['question_number']}/{question['total_questions']} "
              f"[{question['difficulty']}] concept: {question['concept']}")
        print(f"    {question['question_text'][:110]}")

        result = call("POST", "/exam/answer", {
            "user_id": user_id,
            "session_id": session_id,
            "question_id": question["id"],
            "answer": answer_for(question["question_text"], good),
        })
        print(f"    -> score {result['score']}/10 | next difficulty: {result['next_difficulty']}")
        print(f"       reason: {result['difficulty_reason'][:110]}")

        if result["exam_completed"]:
            print("\n=== Exam complete ===")
            break
        if result.get("next_question"):
            question = result["next_question"]
        else:
            nxt = call("POST", "/exam/question", {"user_id": user_id, "session_id": session_id})
            if nxt["exam_completed"] or not nxt["question"]:
                print("\n=== Exam complete ===")
                break
            question = nxt["question"]

    print("\n=== Progress ===")
    progress = call("GET", f"/exam/progress/{user_id}")
    print(f"total={progress['total_questions']} avg={progress['overall_average']} "
          f"strongest={progress['strongest_topic']} weakest={progress['weakest_topic']}")
    print(f"mastered: {[c['concept'] for c in progress['mastered_concepts']]}")
    print(f"weak:     {[c['concept'] for c in progress['weak_concepts']]}")

    print("\n=== Analysis ===")
    analysis = call("GET", f"/exam/analysis/{user_id}")
    print(f"observation: {analysis['observation'][:180]}")
    print(f"focus: {analysis['recommended_focus'][:120]}")
    print(f"strategy: {analysis['strategy']}")

    print("\n=== History (last 3) ===")
    history = call("GET", f"/exam/history/{user_id}")
    for item in history["items"][:3]:
        print(f"  {item['topic']}/{item['difficulty']} {item['concept']}: {item['score']}")


if __name__ == "__main__":
    main()
