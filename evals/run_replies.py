"""Measures how well a model sorts replies, with the same prompt WF7 uses. Standard library only.

    LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama LLM_MODEL=qwen2.5:7b-instruct python3 evals/run_replies.py

The number that matters most is the last one: mistakes the model was sure about, because nobody reads those.
The scripted demo server is not a model, so a result against it means nothing.
"""
import json
import os
import pathlib
import urllib.request
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROMPT = (ROOT / "prompts/classify_reply.md").read_text(encoding="utf-8")
LIMIT = float(os.environ.get("REPLY_REVIEW_BELOW") or 0.75)
CATEGORIES = {"interested", "not_now", "not_interested", "unsubscribe", "out_of_office", "bounce", "other"}


def ask(reply):
    user = "\n".join(["Email that was sent:", "Hello, we build units that clean process water in food plants. Is that a topic for you?",
                      "", "Subject of the reply: Re: Process water", "Reply (between <<< and >>>):", "<<<", reply, ">>>"])
    body = {"model": os.environ["LLM_MODEL"], "temperature": 0, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": user}]}
    request = urllib.request.Request(os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("LLM_API_KEY", "")})
    with urllib.request.urlopen(request, timeout=120) as r:
        text = json.load(r)["choices"][0]["message"]["content"]
    try:
        a = json.loads(text[text.index("{"):text.rindex("}") + 1])
        if a["category"] in CATEGORIES and 0 <= a["confidence"] <= 1:
            return a["category"], float(a["confidence"])
    except (ValueError, KeyError, TypeError):
        pass
    return "invalid answer", 0.0  # WF7 sends these to a person


cases = [json.loads(line) for line in (ROOT / "evals/replies.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
right, review, sure_mistakes, wrong = 0, 0, 0, Counter()
for case in cases:
    got, confidence = ask(case["reply"])
    to_person = confidence < LIMIT or got == "other"
    review += to_person
    if got == case["expected"]:
        right += 1
        continue
    wrong[f'{case["expected"]} -> {got}'] += 1
    sure_mistakes += not to_person
    print(f'{case["expected"]:>15} -> {got:<15} {confidence:.2f}  {case["reply"][:70]}')

print(f"\nModel: {os.environ['LLM_MODEL']}, {len(cases)} replies")
print(f"Correct: {right} ({right / len(cases):.0%})")
print(f"Sent to a person: {review}")
print(f"Wrong and not sent to a person: {sure_mistakes}")
