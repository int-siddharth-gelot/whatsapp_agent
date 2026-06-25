from functools import lru_cache
from typing import Dict,List

#from sentence_transformers import CrossEncoder
from app.core.logger import logger


RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"

#@lru_cache(maxsize=1)
#def get_reranker() -> CrossEncoder:
   # logger.info("Loading reranker model: %s",RERANKER_MODEL)

   # return CrossEncoder(
 #       RERANKER_MODEL,trust_remote_code=True
 #   )


class Reranker:

    def __init__(self):
        self.model = None

    def rerank(
            self,
            query: str,
            chunks: List[Dict],
            top_k: int = 5,
    ) -> List[Dict]:
        
        if not chunks:
            return []
        
        pairs = [
            (query,chunk.get("text",""))
            for chunk in chunks
        ]

        scores = self.model.predict(pairs)

        reranked = []

        for chunk,score in zip(chunks,scores):
            item = dict(chunk)

            item["reranker_score"] = float(score)

            reranked.append(item)

        reranked.sort(
            key=lambda x:x["reranker_score"],
            reverse=True
        )

        return reranked[:top_k]
    

@lru_cache(maxsize=1)
def get_reranker_service() ->  Reranker:
    return Reranker()

@lru_cache(maxsize=1)
def get_reranker_service():
    return Reranker()
