# debug_retrieval.py
import asyncio
from app.pipeline_vector.hybrid_search import HybridSearch
from app.pipeline_vector.bm25 import BM25Index
from app.pipeline_vector.vector_database import VectorDatabase

async def main():
    db = VectorDatabase()
    bm25 = BM25Index(db)
    count = bm25.build()
    print(f"BM25 built with {count} entries\n")

    hs = HybridSearch(bm25_index=bm25)
    results = hs.search("unpacking and storage", top_k=5)

    for i, r in enumerate(results):
        print(f"Rank {i+1} | score={r['score']:.3f} | page={r.get('page')} | source={r.get('source_file')}")
        print(r['text'][:300])
        print("---")

asyncio.run(main())