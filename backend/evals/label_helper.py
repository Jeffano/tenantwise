"""Labeling helper: shows what retrieval returns for each draft question, so you can
decide which sections truly answer it.

Read the text before you label anything. If you simply accept whatever retrieval
returns, the eval would grade retrieval against itself and could never catch a miss.

Run from backend:  python -m evals.label_helper evals/draft_questions.jsonl
"""
import asyncio
import json
import sys
from pathlib import Path

from app import db
from app.retrieval import retrieve


async def main(path: str) -> None:
    await db.init_pool()
    try:
        for line in Path(path).read_text().splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            res = await retrieve(item["question"], k=10)
            print(f"\n=== {item['id']}: {item['question']}  (top similarity {res.top_similarity:.3f})")
            for c in res.chunks:
                snippet = c.text[:110].replace("\n", " ")
                print(f"  {c.section_ref:<60} {snippet}")
    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "evals/draft_questions.jsonl"))