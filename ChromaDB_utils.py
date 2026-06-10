# ChromaDB_utils.py
from functools import lru_cache

try:
    from sentence_transformers import CrossEncoder
except Exception:
    CrossEncoder = None

import chromadb
from chromadb.utils import embedding_functions

CHROMA_PLOT_PATH = "./chroma_plot_db" 
PLOT_COLLECTION_NAME = "hp_plot_events"

CHROMA_CHR_PATH = "./chroma_character_db"
CHR_COLLECTION_NAME = "hp_characters"
RERANKER_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache(maxsize=1)
def get_embedding_fn():
    try:
        return embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
    except (ImportError, ValueError):
        return embedding_functions.DefaultEmbeddingFunction()


@lru_cache(maxsize=1)
def get_plot_collection():
    plot_client = chromadb.PersistentClient(path=CHROMA_PLOT_PATH)
    return plot_client.get_collection(
        name=PLOT_COLLECTION_NAME,
        embedding_function=get_embedding_fn()
    )


@lru_cache(maxsize=1)
def get_character_collection():
    chr_client = chromadb.PersistentClient(path=CHROMA_CHR_PATH)
    return chr_client.get_collection(
        name=CHR_COLLECTION_NAME,
        embedding_function=get_embedding_fn()
    )


@lru_cache(maxsize=1)
def get_reranker():
    if CrossEncoder is None:
        return None

    try:
        return CrossEncoder(RERANKER_MODEL_NAME)
    except Exception:
        return None


def _rerank_query_results(search_query, chroma_results, final_top_k):
    documents = chroma_results.get("documents", [[]])
    metadatas = chroma_results.get("metadatas", [[]])
    distances = chroma_results.get("distances", [[]])

    docs = documents[0] if documents and documents[0] else []
    metas = metadatas[0] if metadatas and metadatas[0] else []
    dists = distances[0] if distances and distances[0] else []

    if not docs:
        return {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "rerank_scores": [[]],
            "reranker_enabled": False,
        }

    reranker = get_reranker()
    if reranker is None:
        keep = min(final_top_k, len(docs))
        return {
            "documents": [docs[:keep]],
            "metadatas": [metas[:keep]],
            "distances": [dists[:keep]],
            "rerank_scores": [[]],
            "reranker_enabled": False,
        }

    pairs = [[search_query, doc] for doc in docs]
    scores = reranker.predict(pairs)

    zipped = []
    for index, doc in enumerate(docs):
        zipped.append(
            {
                "document": doc,
                "metadata": metas[index] if index < len(metas) else {},
                "distance": dists[index] if index < len(dists) else None,
                "rerank_score": float(scores[index]),
            }
        )

    zipped.sort(key=lambda item: item["rerank_score"], reverse=True)
    top_items = zipped[: min(final_top_k, len(zipped))]

    return {
        "documents": [[item["document"] for item in top_items]],
        "metadatas": [[item["metadata"] for item in top_items]],
        "distances": [[item["distance"] for item in top_items]],
        "rerank_scores": [[item["rerank_score"] for item in top_items]],
        "reranker_enabled": True,
    }


def search_nuance_by_indices(search_query, movie_index, event_index, source_name, target_name):
    collection = get_plot_collection()

    def _query_with_direction(src, tgt):
        where_clause = {
            "$and": [
                {"doc_type": "relationship"},
                {"movie_index": movie_index},
                {"event_index": event_index},
                {"source_character": src},
                {"target_character": tgt},
            ]
        }

        return collection.query(
            query_texts=[search_query],
            where=where_clause,
            n_results=1,
            include=["documents", "metadatas", "distances"],
        )

    results = _query_with_direction(source_name, target_name)
    top_docs = results.get("documents", [[]])
    if not top_docs or not top_docs[0]:
        results = _query_with_direction(target_name, source_name)

    return results

def search_personality_by_name(search_query, character_name):
    where_clause = {
        "name": character_name
    }

    results = get_character_collection().query( 
        query_texts=[search_query],
        where=where_clause,
        n_results=1,
        include=["documents", "metadatas", "distances"] # 검색 결과에 문서 내용과 메타데이터, 거리 정보 포함
    )
    
    return results

def search_relationship_fallback(search_query, char1, char2, final_top_k=3):
    """
    정확한 인덱스 매칭에 실패했을 때, 두 캐릭터 간의 모든 상호작용 문서를 넓게 검색하고 
    CrossEncoder 리랭커로 질문과 가장 관련성 높은 문서를 추려냅니다.
    """
    collection = get_plot_collection()
    
    def _query_broad(src, tgt):
        where_clause = {
            "$and": [
                {"doc_type": "relationship"},
                {"source_character": src},
                {"target_character": tgt},
            ]
        }
        return collection.query(
            query_texts=[search_query],
            where=where_clause,
            n_results=20, # 리랭킹을 위해 넉넉하게 후보군을 가져옵니다.
            include=["documents", "metadatas", "distances"],
        )

    # 1. 정방향 넓은 검색
    results = _query_broad(char1, char2)
    docs = results.get("documents", [[]])[0]
    
    # 2. 결과가 없으면 역방향 넓은 검색 시도
    if not docs:
        results = _query_broad(char2, char1)
        docs = results.get("documents", [[]])[0]

    # 3. 가져온 20개의 후보 문서를 리랭커에 통과시켜 최종 상위 N개만 반환
    if docs:
        return _rerank_query_results(search_query, results, final_top_k=final_top_k)
    else:
        return results # 빈 결과 반환


def search_plot_archive(search_query, n_results=5):
    initial_top_k = max(20, n_results)
    results = get_plot_collection().query(
        query_texts=[search_query],
        n_results=initial_top_k,
        include=["documents", "metadatas", "distances"]
    )
    return _rerank_query_results(search_query, results, final_top_k=n_results)


def search_character_archive(search_query, n_results=1):
    results = get_character_collection().query(
        query_texts=[search_query],
        n_results=n_results,
        include=["documents", "metadatas", "distances"]
    )
    return results


def search_archive(search_query, n_results=5):
    return {
        "plot": search_plot_archive(search_query, n_results=n_results),
        "personality": search_character_archive(search_query, n_results=n_results)
    }