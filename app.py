#!/usr/bin/env python3
"""
Interview Agent Scoring API - Stable Complete Version

Key fixes & improvements applied:
- Robust JSON extraction from LLM outputs via safe_json()
- Deterministic, explicit prompt schemas (model asked to emit only values for known keys)
- Unified time adjustment field ("time_adj") across agents
- Safer LLM wrapper that tolerates nested response shapes and common provider keys
- No brittle substring slicing; fallback dictionaries used on parse failure
- Consistent scoring flow and clipping after all adjustments
- Endpoints: /score-answer, /rank-interviewers, /rank-candidates, /health
"""

import os
import json
import re
import html
import requests
from datetime import datetime
from flask import Flask, request, jsonify
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
import statistics
from typing import Optional, Dict, Any

app = Flask(__name__)
executor = ThreadPoolExecutor(max_workers=16)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_API_URL = os.environ.get(
    "GEMINI_API_URL",
    "https://generative.googleapis.com/v1/models/gemini-2.5-pro"
)
TIMEOUT = int(os.environ.get("LLM_TIMEOUT", "20"))

# ----------------------------- Utilities -----------------------------


def clean(s: Any) -> str:
    if not isinstance(s, str):
        s = str(s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def safe_json(s: Optional[str]) -> Optional[Dict]:
    """
    Extract the first well-formed JSON object from a string using balanced-brace scanning.
    Returns None if nothing parseable is found.
    """
    if not isinstance(s, str):
        return None
    stack = []
    start = None
    for i, ch in enumerate(s):
        if ch == "{":
            if not stack:
                start = i
            stack.append("{")
        elif ch == "}":
            if stack:
                stack.pop()
                if not stack and start is not None:
                    candidate = s[start:i + 1]
                    try:
                        return json.loads(candidate)
                    except Exception:
                        # try continue scanning in case of nested junk
                        start = None
                        continue
    return None


def robust_extract_json(data: Any) -> Optional[Dict]:
    """
    Handle structured LLM responses that might include dicts or 'choices' lists or nested fields.
    """
    if isinstance(data, dict):
        # If it's already a dict and looks like the schema we want, return it.
        # Otherwise, search common keys.
        candidate_keys = ["output", "response", "result", "data", "choices", "content", "text"]
        # Directly return if looks like the desired dict (simple heuristic)
        if any(k in data for k in ("keywords", "phrases", "concepts", "facts", "correctness")):
            return data
        for k in candidate_keys:
            if k in data:
                v = data[k]
                if isinstance(v, dict):
                    return v
                if isinstance(v, list) and v:
                    # often choices is a list of dicts
                    first = v[0]
                    if isinstance(first, dict):
                        # try common nested keys
                        for inner_k in ("content", "message", "text"):
                            if inner_k in first:
                                if isinstance(first[inner_k], dict):
                                    return first[inner_k]
                                if isinstance(first[inner_k], str):
                                    parsed = safe_json(first[inner_k])
                                    if parsed:
                                        return parsed
                        # else return first dict if likely
                        return first
                if isinstance(v, str):
                    parsed = safe_json(v)
                    if parsed:
                        return parsed
    elif isinstance(data, list) and data:
        # try to parse first element
        first = data[0]
        if isinstance(first, dict):
            return first
        if isinstance(first, str):
            parsed = safe_json(first)
            if parsed:
                return parsed
    elif isinstance(data, str):
        parsed = safe_json(data)
        if parsed:
            return parsed
    return None


def clamp_score(x: float, lo: int = 1, hi: int = 5) -> int:
    return max(lo, min(hi, int(round(x))))


# ----------------------------- LLM wrapper -----------------------------


def llm(prompt: str) -> Any:
    """
    Calls the configured LLM endpoint. Returns either a parsed JSON/dict when available
    or the raw text. This wrapper tries common response shapes and falls back gracefully.
    """
    if not GEMINI_API_KEY:
        return ""
    try:
        headers = {
            "Authorization": f"Bearer {GEMINI_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "prompt": prompt,
            "max_tokens": 512,
            "temperature": 0.0,
        }
        r = requests.post(GEMINI_API_URL, json=payload, headers=headers, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        # First try to extract a json-like object from common fields
        extracted = robust_extract_json(data)
        if extracted:
            return extracted
        # If failed, try to extract from raw text dump in 'data' or 'choices'
        text_candidates = []
        if isinstance(data, dict):
            for k in ("output", "text", "generated_text", "content"):
                if k in data and isinstance(data[k], str):
                    text_candidates.append(data[k])
            ch = data.get("choices", [])
            if isinstance(ch, list):
                for c in ch:
                    if isinstance(c, dict):
                        for sub in ("text", "message", "content"):
                            v = c.get(sub)
                            if isinstance(v, str):
                                text_candidates.append(v)
        if not text_candidates and isinstance(data, str):
            text_candidates.append(data)
        for txt in text_candidates:
            parsed = safe_json(txt)
            if parsed:
                return parsed
        # As last resort, return raw response object
        return data
    except Exception:
        return ""


# ------------------- Difficulty & Category Mappings -------------------

DIFFICULTY_MULTIPLIERS = {
    "easy": 0.8,
    "medium": 1.0,
    "hard": 1.3,
    "expert": 1.6
}

CATEGORY_WEIGHTS = {
    "algorithms": {"correctness": 0.40, "relevance": 0.25, "structure": 0.20, "efficiency": 0.15},
    "system_design": {"correctness": 0.30, "relevance": 0.30, "structure": 0.25, "efficiency": 0.15},
    "behavioral": {"correctness": 0.25, "relevance": 0.35, "structure": 0.30, "efficiency": 0.10},
    "coding": {"correctness": 0.35, "relevance": 0.25, "structure": 0.20, "efficiency": 0.20},
    "theoretical": {"correctness": 0.40, "relevance": 0.30, "structure": 0.20, "efficiency": 0.10},
    "default": {"correctness": 0.32, "relevance": 0.28, "structure": 0.25, "efficiency": 0.15}
}


# ------------------- Agent 0 (Rubric Generator) -------------------


DEFAULT_RUBRIC = {
    "keywords": [],
    "phrases": [],
    "concepts": [],
    "must_include": [],
    "forbidden": [],
    "ideal_structure": [],
    "expected_depth": "moderate",
    "time_complexity_expected": "unknown",
    "key_insights": [],
    "difficulty": "medium",
    "category": "default"
}


def agent_0_rubric(question: str, difficulty: str = "medium", category: str = "default") -> Dict:
    """
    Generate a deterministic rubric by asking the model to fill only the known keys.
    If LLM fails, return DEFAULT_RUBRIC with provided difficulty/category.
    """
    schema_keys = list(DEFAULT_RUBRIC.keys())
    prompt = (
        "You are a rubric generation assistant. Output STRICT JSON that matches exactly the keys below (use only JSON):\n"
        f"{json.dumps({k: '...' for k in schema_keys}, indent=2)}\n\n"
        "Instructions: Fill arrays with short strings. 'expected_depth' must be one of 'shallow', 'moderate', 'deep'.\n"
        f"Context: difficulty={difficulty}, category={category}\nQuestion: {clean(question)}\n\nJSON:"
    )

    out = llm(prompt)
    rubric = {}
    if isinstance(out, dict):
        rubric = out
    else:
        # try parsing a JSON block if out is text
        parsed = safe_json(str(out))
        if parsed:
            rubric = parsed

    if not isinstance(rubric, dict):
        rubric = {}
    # Ensure keys exist and coerce types
    final = {}
    for k, v in DEFAULT_RUBRIC.items():
        if k in rubric:
            final[k] = rubric[k]
        else:
            final[k] = v
    final["difficulty"] = difficulty
    final["category"] = category
    return final


# ------------------- Agent A (Evidence Extractor) -------------------

DEFAULT_EVIDENCE = {
    "facts": [],
    "reasoning": [],
    "structure": "unknown",
    "density": 0.0,
    "hallucination_risk": 0.5,
    "depth": "moderate",
    "code_quality": 0.5,
    "examples_count": 0,
    "technical_terms": [],
    "word_count": 0,
    "length_appropriateness": 0.7
}


def agent_A_extract(answer: str, question: str, expected_length: Optional[int] = None) -> Dict:
    """
    Extract evidence from an answer. The prompt enforces a strict JSON schema.
    """
    prompt_schema = {
        "facts": "... (list of key factual claims extracted from the answer)",
        "reasoning": "... (list of reasoning steps / claims)",
        "structure": "... (short label: 'linear'/'top-down'/'mixed'/'unknown')",
        "density": "... (0.0-1.0)",
        "hallucination_risk": "... (0.0-1.0)",
        "depth": "... ('shallow'|'moderate'|'deep')",
        "code_quality": "... (0.0-1.0)",
        "examples_count": "... (integer)",
        "technical_terms": "... (list of short terms)"
    }

    prompt = (
        "Extract evidence from the answer. Output STRICT JSON with only the following keys and types.\n"
        f"{json.dumps(prompt_schema, indent=2)}\n\n"
        f"Question: {clean(question)}\nAnswer: {clean(answer)}\n\nJSON:"
    )

    out = llm(prompt)
    evidence = {}
    if isinstance(out, dict):
        evidence = out
    else:
        parsed = safe_json(str(out))
        if parsed:
            evidence = parsed

    if not isinstance(evidence, dict):
        evidence = {}

    # Fill defaults and compute derived fields
    result = {}
    for k, v in DEFAULT_EVIDENCE.items():
        if k in evidence:
            result[k] = evidence[k]
        else:
            result[k] = v

    try:
        word_count = len(clean(answer).split())
    except Exception:
        word_count = 0
    result["word_count"] = word_count

    if expected_length:
        try:
            length_ratio = word_count / float(expected_length)
            result["length_appropriateness"] = min(1.0, max(0.0, 1.0 - abs(1.0 - length_ratio)))
        except Exception:
            result["length_appropriateness"] = 0.7
    else:
        result["length_appropriateness"] = result.get("length_appropriateness", 0.7)

    # Coerce numeric types
    for k in ("density", "hallucination_risk", "code_quality"):
        try:
            result[k] = float(result.get(k, 0.0))
        except Exception:
            result[k] = 0.0

    try:
        result["examples_count"] = int(result.get("examples_count", 0))
    except Exception:
        result["examples_count"] = 0

    return result


# ------------------- Agent B (Rater) -------------------

DEFAULT_RATING = {
    "correctness": 3,
    "relevance": 3,
    "structure": 3,
    "efficiency": 3,
    "summary": "Neutral",
    "improvement": "",
    "confidence": 0.5,
    "strengths": [],
    "weaknesses": [],
    "time_adj": 0.0
}


def agent_B_rate(evidence: Dict, rubric: Dict, time_taken: Optional[float] = None, expected_time: Optional[float] = None) -> Dict:
    """
    Ask the model to rate the answer relative to the rubric. Model returns a strict JSON.
    Always include 'time_adj' for time-based bonus/penalty.
    """
    prompt_schema = {
        "correctness": "1-5 (int)",
        "relevance": "1-5 (int)",
        "structure": "1-5 (int)",
        "efficiency": "1-5 (int)",
        "summary": "short summary string",
        "improvement": "short suggestion string",
        "confidence": "0.0-1.0 (float)",
        "strengths": "list of short strings",
        "weaknesses": "list of short strings",
        "time_adj": "float (positive for bonus, negative for penalty)"
    }

    prompt = (
        "Rate the provided evidence against the rubric. Output STRICT JSON matching only these keys:\n"
        f"{json.dumps(prompt_schema, indent=2)}\n\n"
        f"Rubric: {json.dumps(rubric)}\nEvidence: {json.dumps(evidence)}\n"
    )

    if time_taken is not None and expected_time is not None:
        prompt += f"TimeTaken: {time_taken} seconds. ExpectedTime: {expected_time} seconds.\n"

    prompt += "\nJSON:"

    out = llm(prompt)
    rating = {}
    if isinstance(out, dict):
        rating = out
    else:
        parsed = safe_json(str(out))
        if parsed:
            rating = parsed

    if not isinstance(rating, dict):
        rating = {}

    # Ensure all keys present and coerce types
    final = {}
    for k, v in DEFAULT_RATING.items():
        final[k] = rating.get(k, v)

    # Coerce numeric and int fields
    try:
        final["correctness"] = int(final.get("correctness", 3))
    except Exception:
        final["correctness"] = 3
    try:
        final["relevance"] = int(final.get("relevance", 3))
    except Exception:
        final["relevance"] = 3
    try:
        final["structure"] = int(final.get("structure", 3))
    except Exception:
        final["structure"] = 3
    try:
        final["efficiency"] = int(final.get("efficiency", 3))
    except Exception:
        final["efficiency"] = 3
    try:
        final["confidence"] = float(final.get("confidence", 0.5))
    except Exception:
        final["confidence"] = 0.5
    try:
        final["time_adj"] = float(final.get("time_adj", 0.0))
    except Exception:
        # If model returned separate bonus/penalty keys, normalize them
        final["time_adj"] = float(rating.get("time_adj", rating.get("time_bonus", rating.get("time_penalty", 0.0))))

    # If time fields were provided but model didn't compute, compute a heuristic time_adj
    if time_taken is not None and expected_time is not None and final.get("time_adj", 0.0) == 0.0:
        try:
            time_ratio = float(time_taken) / float(expected_time)
            if time_ratio < 0.5:
                final["time_adj"] = -0.2
            elif time_ratio > 2.0:
                final["time_adj"] = -0.3
            else:
                final["time_adj"] = 0.1
        except Exception:
            final["time_adj"] = 0.0

    return final


# ------------------- Agent C (Corrector / Final Scorer) -------------------


def agent_C_correct(rating: Dict, evidence: Dict, rubric: Dict, difficulty: str = "medium", category: str = "default") -> Dict:
    """
    Compute final score and detailed breakdown deterministically using rating + evidence + rubric.
    """
    c = rating.get("correctness", 3)
    r = rating.get("relevance", 3)
    s = rating.get("structure", 3)
    e = rating.get("efficiency", 3)

    weights = CATEGORY_WEIGHTS.get(category, CATEGORY_WEIGHTS["default"])
    base = weights["correctness"] * c + weights["relevance"] * r + weights["structure"] * s + weights["efficiency"] * e

    # Must-include penalty
    must = rubric.get("must_include", [])
    text = " ".join(map(str, evidence.get("facts", []) or [])) + " " + " ".join(map(str, rubric.get("keywords", [])))
    missing = sum(1 for m in must if m and m.lower() not in text.lower())
    must_penalty = missing * 0.3
    base -= must_penalty

    # Forbidden terms penalty
    forb = rubric.get("forbidden", [])
    violated = sum(1 for f in forb if f and f.lower() in text.lower())
    forbidden_penalty = violated * 0.5
    base -= forbidden_penalty

    # Hallucination risk penalty
    hr = float(evidence.get("hallucination_risk", 0))
    hallucination_penalty = hr * 1.0
    base -= hallucination_penalty

    # Density bonus
    dens = float(evidence.get("density", 0))
    density_bonus = 0.3 if (dens > 0.6 and s >= 3) else 0.0
    base += density_bonus

    # Depth alignment bonus
    expected_depth = rubric.get("expected_depth", "moderate")
    actual_depth = evidence.get("depth", "moderate")
    depth_bonus = 0.2 if expected_depth == actual_depth else 0.0
    base += depth_bonus

    # Code quality bonus for coding/algorithms
    code_quality_bonus = 0.0
    if category in ["coding", "algorithms"]:
        code_quality = float(evidence.get("code_quality", 0.5))
        code_quality_bonus = (code_quality - 0.5) * 0.4
        base += code_quality_bonus

    # Time adjustment (unified)
    time_adjustment = float(rating.get("time_adj", 0.0))
    base += time_adjustment

    # Length appropriateness
    length_score = float(evidence.get("length_appropriateness", 0.7))
    length_bonus = (length_score - 0.5) * 0.3
    base += length_bonus

    # Apply difficulty multiplier
    difficulty_mult = DIFFICULTY_MULTIPLIERS.get(difficulty, 1.0)
    base *= difficulty_mult

    # Final numeric conversion and clipping
    score_value = base
    score = clamp_score(score_value, 1, 5)

    breakdown = {
        "base_score": round(weights["correctness"] * c + weights["relevance"] * r + weights["structure"] * s + weights["efficiency"] * e, 2),
        "correctness": c,
        "relevance": r,
        "structure": s,
        "efficiency": e,
        "must_penalty": round(must_penalty, 2),
        "forbidden_penalty": round(forbidden_penalty, 2),
        "hallucination_penalty": round(hallucination_penalty, 2),
        "density_bonus": round(density_bonus, 2),
        "depth_bonus": round(depth_bonus, 2),
        "code_quality_bonus": round(code_quality_bonus, 2),
        "time_adjustment": round(time_adjustment, 2),
        "length_bonus": round(length_bonus, 2),
        "difficulty_multiplier": difficulty_mult
    }

    return {
        "score": score,
        "summary": clean(rating.get("summary", ""))[:1000],
        "improvement": clean(rating.get("improvement", ""))[:1000],
        "confidence": float(rating.get("confidence", 0.5)),
        "breakdown": breakdown,
        "strengths": rating.get("strengths", []),
        "weaknesses": rating.get("weaknesses", [])
    }


# ------------------- Pipeline Functions -------------------


def process_single_answer(question_data: Dict, answer: str, metadata: Dict) -> Dict:
    """
    Process a single user's answer with enhanced scoring.
    """
    q_text = question_data.get("text", "")
    difficulty = question_data.get("difficulty", "medium")
    category = question_data.get("category", "default")
    expected_length = question_data.get("expected_length", 100)
    expected_time = question_data.get("expected_time", 300)

    time_taken = metadata.get("time_taken")
    user_id = metadata.get("user_id", "anonymous")

    ans = clean(answer)

    rubric = agent_0_rubric(q_text, difficulty, category)
    ev = agent_A_extract(ans, q_text, expected_length)
    rt = agent_B_rate(ev, rubric, time_taken, expected_time)
    final = agent_C_correct(rt, ev, rubric, difficulty, category)

    return {
        "user_id": user_id,
        "score": final["score"],
        "summary": final["summary"],
        "improvement": final["improvement"],
        "confidence": final["confidence"],
        "breakdown": final["breakdown"],
        "strengths": final["strengths"],
        "weaknesses": final["weaknesses"],
        "analytics": {
            "word_count": ev.get("word_count", 0),
            "depth": ev.get("depth", "unknown"),
            "code_quality": ev.get("code_quality", 0),
            "examples_count": ev.get("examples_count", 0),
            "technical_terms": ev.get("technical_terms", []),
            "time_taken": time_taken,
            "expected_time": expected_time
        },
        "metadata": {
            "difficulty": difficulty,
            "category": category,
            "timestamp": metadata.get("timestamp", datetime.now().isoformat())
        }
    }


def process_interviewer(interviewer_data: Dict, questions: list) -> Dict:
    """
    Process all answers from a single interviewer across multiple questions.
    """
    interviewer_id = interviewer_data.get("id", "unknown")
    interviewer_name = interviewer_data.get("name", "Unknown")
    answers = interviewer_data.get("answers", [])

    if len(answers) != len(questions):
        return {
            "interviewer_id": interviewer_id,
            "interviewer_name": interviewer_name,
            "error": "Number of answers does not match number of questions"
        }

    results = []
    category_scores = defaultdict(list)
    difficulty_scores = defaultdict(list)
    all_scores = []

    for idx, (question, answer) in enumerate(zip(questions, answers)):
        q_text = question.get("text", "")
        difficulty = question.get("difficulty", "medium")
        category = question.get("category", "default")
        expected_length = question.get("expected_length", 100)
        expected_time = question.get("expected_time", 300)

        ans = clean(answer)

        rubric = agent_0_rubric(q_text, difficulty, category)
        ev = agent_A_extract(ans, q_text, expected_length)
        rt = agent_B_rate(ev, rubric, None, expected_time)
        final = agent_C_correct(rt, ev, rubric, difficulty, category)

        score = final["score"]
        all_scores.append(score)
        category_scores[category].append(score)
        difficulty_scores[difficulty].append(score)

        results.append({
            "question_index": idx,
            "score": score,
            "summary": final["summary"],
            "confidence": final["confidence"]
        })

    avg_score = round(statistics.mean(all_scores), 2) if all_scores else 0.0
    score_variance = statistics.variance(all_scores) if len(all_scores) > 1 else 0.0
    consistency_score = max(0.0, 1.0 - (score_variance / 5.0))

    category_performance = {}
    for cat, scores in category_scores.items():
        category_performance[cat] = {
            "average": round(statistics.mean(scores), 2),
            "count": len(scores)
        }

    difficulty_performance = {}
    for diff, scores in difficulty_scores.items():
        difficulty_performance[diff] = {
            "average": round(statistics.mean(scores), 2),
            "count": len(scores)
        }

    distribution = {
        "min": min(all_scores) if all_scores else 0,
        "max": max(all_scores) if all_scores else 0,
        "median": round(statistics.median(all_scores), 2) if all_scores else 0,
        "std_dev": round(statistics.stdev(all_scores), 2) if len(all_scores) > 1 else 0
    }

    return {
        "interviewer_id": interviewer_id,
        "interviewer_name": interviewer_name,
        "overall_score": avg_score,
        "consistency_score": round(consistency_score, 2),
        "total_questions": len(questions),
        "category_performance": category_performance,
        "difficulty_performance": difficulty_performance,
        "question_results": results,
        "score_distribution": distribution
    }


# ------------------- API Endpoints -------------------


@app.route("/score-answer", methods=["POST"])
def score_answer():
    try:
        data = request.get_json(force=True, silent=True) or {}

        if "question" not in data:
            return jsonify({"error": "Missing 'question' field"}), 400
        if "answer" not in data:
            return jsonify({"error": "Missing 'answer' field"}), 400

        question = data.get("question")
        answer = data.get("answer")
        metadata = data.get("metadata", {})

        if not isinstance(question, dict) or "text" not in question:
            return jsonify({"error": "Question must be a dict with 'text' field"}), 400

        result = process_single_answer(question, answer, metadata)
        return jsonify(result), 200

    except Exception as e:
        return jsonify({"error": f"Internal error: {str(e)}"}), 500


@app.route("/rank-interviewers", methods=["POST"])
def rank_interviewers():
    try:
        data = request.get_json(force=True, silent=True) or {}

        if "questions" not in data:
            return jsonify({"error": "Missing 'questions' field"}), 400
        if "interviewers" not in data:
            return jsonify({"error": "Missing 'interviewers' field"}), 400

        questions = data.get("questions", [])
        interviewers = data.get("interviewers", [])

        if not isinstance(questions, list) or len(questions) == 0:
            return jsonify({"error": "'questions' must be a non-empty list"}), 400
        if not isinstance(interviewers, list) or len(interviewers) == 0:
            return jsonify({"error": "'interviewers' must be a non-empty list"}), 400

        # Process interviewers in parallel and collect results
        futures = [executor.submit(process_interviewer, intr, questions) for intr in interviewers]
        results = [f.result() for f in as_completed(futures)]

        # Sort primarily by overall_score desc, then by consistency desc
        results.sort(key=lambda x: (x.get("overall_score", 0), x.get("consistency_score", 0)), reverse=True)

        return jsonify({
            "total_interviewers": len(results),
            "total_questions": len(questions),
            "rankings": results
        }), 200

    except Exception as e:
        return jsonify({"error": f"Internal error: {str(e)}"}), 500


@app.route("/rank-candidates", methods=["POST"])
def rank_candidates():
    """
    Modernized rank-candidates: expects question object (dict) and candidates list with elements:
    {"id": "...", "answer": "...", "metadata": {...}} (metadata optional)
    """
    try:
        data = request.get_json(force=True, silent=True) or {}
        question = data.get("question")
        candidates = data.get("candidates", [])

        if not isinstance(question, dict) or "text" not in question:
            return jsonify({"error": "Missing or invalid 'question' object with 'text'"}), 400
        if not isinstance(candidates, list):
            return jsonify({"error": "'candidates' must be a list"}), 400

        futures = []
        for c in candidates:
            cid = c.get("id")
            ans = c.get("answer", "")
            meta = c.get("metadata", {})
            futures.append(executor.submit(process_single_answer, question, ans, meta))

        out = [f.result() for f in as_completed(futures)]

        # Attempt to re-associate IDs and sort by score
        for idx, res in enumerate(out):
            # find corresponding candidate id if possible
            try:
                res_id = candidates[idx].get("id") if idx < len(candidates) else None
                if res_id:
                    res["candidate_id"] = res_id
            except Exception:
                pass

        out.sort(key=lambda x: x.get("score", 0), reverse=True)
        return jsonify(out), 200

    except Exception as e:
        return jsonify({"error": f"Internal error: {str(e)}"}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "healthy",
        "service": "Interview Agent Scoring API",
        "version": "2.0.1",
        "endpoints": [
            "/score-answer",
            "/rank-interviewers",
            "/rank-candidates",
            "/health"
        ]
    }), 200


if __name__ == "__main__":
    # Production deployments should use a WSGI server. Debug disabled by default.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 80)), debug=False)
