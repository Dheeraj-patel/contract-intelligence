import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.rag.prompts import NO_ANSWER
from app.rag.query import ask
from evals.dataset import CASES

NO_ANSWER_MARKERS = [NO_ANSWER.lower(), "not found", "nahi mili", "not mentioned"]


def norm(text: str) -> str:
    return text.lower().replace(",", "")


def run_case(case: dict) -> dict:
    start = time.perf_counter()
    try:
        r = ask(case["q"], client_id=case["client"])
    except RuntimeError as e:
        return {"id": case["id"], "passed": False, "error": str(e)}
    latency_ms = int((time.perf_counter() - start) * 1000)

    answer = r["answer"]
    files = [s["file"] for s in r["sources"]]
    top_score = max((s["score"] for s in r["sources"]), default=0.0)
    said_no = any(m in answer.lower() for m in NO_ANSWER_MARKERS)

    if case.get("expect_no_answer"):
        retrieval_hit = None
        passed = said_no
    else:
        retrieval_hit = case["file"] in files
        passed = (not said_no) and any(norm(k) in norm(answer) for k in case["expect_any"])

    return {
        "id": case["id"], "client": case["client"], "question": case["q"],
        "expect_no_answer": bool(case.get("expect_no_answer")),
        "passed": passed, "retrieval_hit": retrieval_hit,
        "top_score": round(top_score, 3), "llm_called": r["model"] is not None,
        "model": r["model"], "latency_ms": latency_ms, "answer": answer,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-score", type=float, default=settings.min_score)
    parser.add_argument("--delay", type=float, default=4.0, help="free tier rate limit ke liye")
    args = parser.parse_args()
    settings.min_score = args.min_score

    print(f"Running {len(CASES)} cases | min_score={args.min_score} | model={settings.gemini_model}\n")
    results = []
    for case in CASES:
        res = run_case(case)
        results.append(res)
        mark = "✅" if res["passed"] else "❌"
        print(f"{mark} {res['id']:<22} score={res.get('top_score', '-'):<6} llm={res.get('llm_called', '-')}")
        time.sleep(args.delay)

    # ---------- Summary ----------
    answerable = [r for r in results if not r.get("expect_no_answer") and "error" not in r]
    unanswerable = [r for r in results if r.get("expect_no_answer") and "error" not in r]
    passed = sum(r["passed"] for r in results)
    hits = sum(r["retrieval_hit"] for r in answerable)
    ans_ok = sum(r["passed"] for r in answerable)
    ref_ok = sum(r["passed"] for r in unanswerable)
    llm_wasted = sum(r["llm_called"] for r in unanswerable)
    lat = [r["latency_ms"] for r in results if "latency_ms" in r]

    print("\n========== SUMMARY ==========")
    print(f"Overall:            {passed}/{len(results)}")
    print(f"Retrieval hit:      {hits}/{len(answerable)}")
    print(f"Answer accuracy:    {ans_ok}/{len(answerable)}")
    print(f"Refusal accuracy:   {ref_ok}/{len(unanswerable)}")
    print(f"LLM calls on no-answer questions: {llm_wasted} (threshold se bach sakte the)")
    if lat:
        print(f"Avg latency:        {sum(lat) // len(lat)} ms")

    # ---------- Threshold analysis ----------
    ans_scores = [r["top_score"] for r in answerable]
    noans_scores = [r["top_score"] for r in unanswerable if r["client"] != "acme"]
    if ans_scores and noans_scores:
        low_good, high_bad = min(ans_scores), max(noans_scores)
        print("\n---------- Threshold ----------")
        print(f"Answerable questions ka LOWEST top score:   {low_good}")
        print(f"No-answer questions ka HIGHEST top score:   {high_bad}")
        if low_good > high_bad:
            print(f"→ Suggested min_score ≈ {round((low_good + high_bad) / 2, 2)}")
        else:
            print("→ Scores overlap: sirf threshold se alag nahi kar sakte, prompt pe rely karna padega")

    # ---------- Save ----------
    out_dir = Path("evals/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved → {out}")


if __name__ == "__main__":
    main()