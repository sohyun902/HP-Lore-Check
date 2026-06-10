import chromadb
from chromadb.utils import embedding_functions

# ChromaDB 경로 및 컬렉션 이름 설정
CHROMA_PLOT_PATH = "./chroma_plot_db"
PLOT_COLLECTION_NAME = "hp_plot_events"

def check_chromadb_updates():
    print("🔍 ChromaDB 실시간 업데이트 검증 스크립트 시작...\n")

    # 1. ChromaDB 클라이언트 연결
    try:
        client = chromadb.PersistentClient(path=CHROMA_PLOT_PATH)
        
        # 시스템에서 사용하는 기본 임베딩 함수
        emb_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
        
        collection = client.get_collection(
            name=PLOT_COLLECTION_NAME,
            embedding_function=emb_fn
        )
        print(f"✅ 컬렉션 '{PLOT_COLLECTION_NAME}' 로드 성공!")
    except Exception as e:
        print(f"❌ ChromaDB 연결 실패: {e}")
        return

    # 2. 업데이트된 TestAnchor(M999-E999) 데이터 쿼리
    target_movie = 999
    target_event = 999

    print(f"\n🔎 Movie {target_movie} / Event {target_event} 데이터 검색 중...")
    
    # 해당 이벤트 좌표를 가진 모든 청크 데이터를 가져옵니다.
    results = collection.get(
        where={
            "$and": [
                {"movie_index": target_movie},
                {"event_index": target_event}
            ]
        },
        include=["documents", "metadatas"]
    )

    ids = results.get("ids", [])
    docs = results.get("documents", [])
    metas = results.get("metadatas", [])

    if not ids:
        print("⚠️ 업데이트된 데이터가 없습니다. 웹 화면에서 [Confirm] 버튼을 먼저 눌러주세요.")
        return

    print(f"\n🎉 총 {len(ids)}개의 분할 청크(Chunk) 데이터가 확인되었습니다!\n")

    # 3. doc_type 별로 분류하여 예쁘게 출력
    doc_type_counts = {}
    
    for i in range(len(ids)):
        doc_id = ids[i]
        doc_text = docs[i]
        meta = metas[i]
        d_type = meta.get("doc_type", "unknown")
        
        # 카운팅
        doc_type_counts[d_type] = doc_type_counts.get(d_type, 0) + 1

        print("-" * 60)
        print(f"🏷️  [ID명]  : {doc_id}")
        print(f"📂 [타입]  : {d_type.upper()}")
        
        # 관계나 소유권 청크일 경우 메타데이터의 주체/대상 정보 필터 확인
        src = meta.get("source_character", "")
        tgt = meta.get("target_character", "")
        item = meta.get("item_name", "")
        
        if src or tgt or item:
            detail = []
            if src: detail.append(f"주체: {src}")
            if tgt: detail.append(f"대상: {tgt}")
            if item: detail.append(f"아이템: {item}")
            print(f"🔗 [메타데이터]: {' / '.join(detail)}")

        print(f"📝 [본문 텍스트]: \n  \"{doc_text}\"")

    # 4. 최종 요약 통계 출력
    print("=" * 60)
    print("📊 [ChromaDB 적재 요약 통계]")
    for dtype, count in doc_type_counts.items():
        print(f"   - {dtype}: {count}건")
    print("=" * 60)
    print("✅ 검증이 완료되었습니다!")

if __name__ == "__main__":
    check_chromadb_updates()