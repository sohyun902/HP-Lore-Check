from __future__ import annotations

import re
from typing import Dict, List


# ==========================================================
# CONFIG
# ==========================================================

MIN_SENTENCE_WORDS = 4
MAX_SEGMENT_WORDS = 80

SENTENCE_RE = re.compile(
    r"[^.!?]+(?:[.!?]+|$)",
    re.DOTALL,
)

PRONOUN_START_RE = re.compile(
    r"^(?:he|she|it|they|them|his|her|their|this|that|these|those|who|whom|which)\b",
    re.IGNORECASE,
)

CONNECTOR_START_RE = re.compile(
    r"^(?:and|but|because|while|when|after|before|so|then|later|afterwards|next|however|therefore|although|though)\b",
    re.IGNORECASE,
)

ANAPHOR_PRONOUN_RE = re.compile(
    r"\b(?:he|she|it|his|her|its|this|that|these|those|they|them|him|their)\b",
    re.IGNORECASE,
)


# ==========================================================
# NORMALIZATION
# ==========================================================

def normalize_scenario_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n+", " ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    return text.strip()


# ==========================================================
# UTILS
# ==========================================================

def word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text))


def starts_with_pronoun(text: str) -> bool:
    return bool(PRONOUN_START_RE.match(text.strip()))


def starts_with_connector(text: str) -> bool:
    return bool(CONNECTOR_START_RE.match(text.strip()))


def starts_with_connector_followed_by_proper_noun(text: str) -> bool:
    t = text.strip()
    if not starts_with_connector(t):
        return False
    parts = t.split()
    if len(parts) < 2:
        return False
    next_tok = re.sub(r"^[^A-Za-z]*(.*)$", r"\1", parts[1])
    if not next_tok:
        return False
    return next_tok[0].isupper()


# ==========================================================
# SENTENCE SPLIT
# ==========================================================

def split_into_candidate_spans(text: str) -> List[Dict]:
    normalized = normalize_scenario_text(text)
    if not normalized:
        return []

    sentences = []
    for idx, match in enumerate(SENTENCE_RE.finditer(normalized)):
        sentence = match.group(0).strip()
        if not sentence:
            continue
        sentences.append(
            {
                "sentence_id": idx,
                "text": sentence,
                "span_start": match.start(),
                "span_end": match.end(),
            }
        )
    return sentences


# ==========================================================
# CONTEXT DECISION
# ==========================================================

def needs_previous_context(sentence_text: str) -> bool:
    sentence_text = sentence_text.strip()
    if not sentence_text:
        return True
    if word_count(sentence_text) < MIN_SENTENCE_WORDS:
        return True
    if starts_with_pronoun(sentence_text):
        return True
    if starts_with_connector(sentence_text):
        if starts_with_connector_followed_by_proper_noun(sentence_text):
            return False
        return True
    if ANAPHOR_PRONOUN_RE.search(sentence_text):
        return True
    return False


# ==========================================================
# SEGMENT MERGE
# ==========================================================

def merge_contextual_fragments(candidates: List[Dict]) -> List[Dict]:
    if not candidates:
        return []

    segments = []
    current = {
        "text": candidates[0]["text"],
        "sentence_ids": [candidates[0]["sentence_id"]],
        "span_start": candidates[0]["span_start"],
        "span_end": candidates[0]["span_end"],
    }

    for cand in candidates[1:]:
        text = cand["text"]
        merge = False

        if needs_previous_context(text):
            merge = True

        current_words = word_count(current["text"])
        if current_words >= MAX_SEGMENT_WORDS:
            merge = False

        if merge:
            current["text"] += " " + text
            current["span_end"] = cand["span_end"]
            current["sentence_ids"].append(cand["sentence_id"])
        else:
            segments.append(current)
            current = {
                "text": text,
                "sentence_ids": [cand["sentence_id"]],
                "span_start": cand["span_start"],
                "span_end": cand["span_end"],
            }

    segments.append(current)
    return segments


# ==========================================================
# BUILD SEGMENTS (❌ Context 윈도우 완전 제거)
# ==========================================================

def build_segments(text: str) -> List[Dict]:
    candidates = split_into_candidate_spans(text)
    merged = merge_contextual_fragments(candidates)
    
    results = []
    for idx, segment in enumerate(merged):
        results.append(
            {
                "segment_id": idx + 1,
                "text": segment["text"],
                "context_text": "",  # 🌟 빈 값으로 고정하여 화면 노이즈 원천 차단
                "sentence_ids": segment["sentence_ids"],
                "span_start": segment["span_start"],
                "span_end": segment["span_end"],
            }
        )
    return results


# ==========================================================
# LLM INPUT
# ==========================================================

def segment_for_llm_input(text: str) -> List[Dict]:
    segments = build_segments(text)
    output = []

    for seg in segments:
        target = seg["text"]
        
        llm_input_text = (
            "Target Segment:\n"
            f"{target}"
        )

        output.append(
            {
                **seg,
                "llm_input_text": llm_input_text,
            }
        )
    return output

# 예시
# print(segment_for_llm_input("Hermione is a member of Dumbledore's Army. Harry Potter acts as an evil and arrogant person. He is a troublemaker and enjoys to bully weak friends."))