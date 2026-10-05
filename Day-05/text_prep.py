"""Mask PII, chunk documents for RAG, and build fine-tuning records.

Input: JSONL files with id, title, text and optional question and answer.
Token counts are word-based approximations; use the target model's tokenizer or the
Bedrock CountTokens API (where supported) for exact limits.
"""
import argparse
import hashlib
import json
import pathlib
import re

import boto3
from botocore.config import Config

# Kept well under the Comprehend synchronous request size limit.
MAX_SEGMENT_BYTES = 90_000
SYSTEM_PROMPT = "You are a helpful assistant that answers questions about company documents."


def split_for_detection(text):
    """Yield segments below the byte limit, preferring whitespace boundaries."""
    start = 0
    while start < len(text):
        end = min(len(text), start + MAX_SEGMENT_BYTES // 4)  # UTF-8 uses at most 4 bytes
        if end < len(text):
            cut = text.rfind(" ", start, end)
            if cut > start:
                end = cut + 1
        yield text[start:end]
        start = end


def mask_pii(comprehend, text, min_score, language, counts):
    masked = []
    for segment in split_for_detection(text):
        if not segment.strip():
            masked.append(segment)
            continue
        entities = comprehend.detect_pii_entities(Text=segment, LanguageCode=language)["Entities"]
        selected = sorted((e for e in entities if e["Score"] >= min_score),
                          key=lambda e: e["BeginOffset"])
        pieces, cursor = [], 0
        for entity in selected:
            if entity["BeginOffset"] < cursor:  # overlapping span: extend the masked region
                cursor = max(cursor, entity["EndOffset"])
                continue
            pieces.append(segment[cursor:entity["BeginOffset"]])
            pieces.append(f"[{entity['Type']}]")
            cursor = entity["EndOffset"]
            counts[entity["Type"]] = counts.get(entity["Type"], 0) + 1
        pieces.append(segment[cursor:])
        masked.append("".join(pieces))
    return "".join(masked)


def chunk_document(text, max_words, overlap):
    """Structure-aware chunking: split at headings, then window long sections."""
    section, buffer, sections = "Introduction", [], []
    for line in text.splitlines():
        heading = re.match(r"^#{1,6}\s+(.*)", line)
        if heading:
            sections.append((section, " ".join(buffer)))
            section, buffer = heading.group(1).strip(), []
        else:
            buffer.append(line)
    sections.append((section, " ".join(buffer)))

    for name, body in sections:
        words = body.split()
        start = 0
        while start < len(words):
            yield name, " ".join(words[start:start + max_words])
            if start + max_words >= len(words):
                break
            start += max_words - overlap


def tuning_record(question, answer):
    return {
        "schemaVersion": "bedrock-conversation-2024",
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": [
            {"role": "user", "content": [{"text": question}]},
            {"role": "assistant", "content": [{"text": answer}]},
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/opt/ml/processing/input")
    parser.add_argument("--output-dir", default="/opt/ml/processing/output")
    parser.add_argument("--region", required=True)
    parser.add_argument("--language", default="en", choices=["en", "es"])
    parser.add_argument("--min-pii-score", type=float, default=0.5)
    parser.add_argument("--max-words", type=int, default=250)
    parser.add_argument("--overlap-words", type=int, default=40)
    args = parser.parse_args()
    if not 0 <= args.overlap_words < args.max_words:
        parser.error("overlap must be non-negative and smaller than max-words")

    comprehend = boto3.client("comprehend", region_name=args.region,
                              config=Config(retries={"max_attempts": 10, "mode": "adaptive"}))
    output = pathlib.Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    counts = {}
    seen_documents, seen_pairs = set(), set()
    stats = {"documents": 0, "duplicate_documents": 0, "chunks": 0, "tuning_records": 0}

    def mask(value):
        return mask_pii(comprehend, value, args.min_pii_score, args.language, counts)

    files = sorted(pathlib.Path(args.input_dir).rglob("*.jsonl"))
    if not files:
        raise SystemExit("no .jsonl input files found")

    with open(output / "chunks.jsonl", "w", encoding="utf-8") as chunks, \
            open(output / "tuning.jsonl", "w", encoding="utf-8") as tuning:
        for path in files:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    doc = json.loads(line)
                    digest = hashlib.sha256(" ".join(doc["text"].split()).lower().encode()).hexdigest()
                    if digest in seen_documents:
                        stats["duplicate_documents"] += 1
                    else:
                        seen_documents.add(digest)
                        stats["documents"] += 1
                        title = mask(doc.get("title", ""))
                        for index, (section, body) in enumerate(
                                chunk_document(mask(doc["text"]), args.max_words, args.overlap_words)):
                            chunks.write(json.dumps({
                                "chunk_id": f"{doc['id']}-{index:04d}",
                                "text": f"{title} > {section}\n{body}",
                                "metadata": {"source_id": doc["id"], "title": title,
                                             "section": section, "content_hash": digest},
                            }, ensure_ascii=False) + "\n")
                            stats["chunks"] += 1
                    if doc.get("question") and doc.get("answer"):
                        record = tuning_record(mask(doc["question"].strip()), mask(doc["answer"].strip()))
                        signature = json.dumps(record["messages"], sort_keys=True).lower()
                        if signature not in seen_pairs:
                            seen_pairs.add(signature)
                            tuning.write(json.dumps(record, ensure_ascii=False) + "\n")
                            stats["tuning_records"] += 1

    stats["masked_entities"] = counts
    (output / "report.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
