import ChromaDB_utils
import neo4j_utils

def delete_test_data():
    print("🗑️ 테스트 데이터 삭제를 시작합니다...\n")

    # ---------------------------------------------------------
    # 1. ChromaDB 데이터 삭제 (Movie 999/ Event 999 조건)
    # ---------------------------------------------------------
    try:
        collection = ChromaDB_utils.get_plot_collection()
        
        before_count = collection.get(
            where={"$and": [{"movie_index": 999}, {"event_index": 999}]}
        )
        target_count = len(before_count.get("ids", []))

        if target_count > 0:
            collection.delete(
                where={
                    "$and": [
                        {"movie_index": 999},
                        {"event_index": 999}
                    ]
                }
            )
            print(f"✅ ChromaDB: Movie 999 / Event 999 관련 청크 {target_count}개 삭제 완료!")
        else:
            print("⚠️ ChromaDB: 삭제할 Movie 999 / Event 999 데이터가 없습니다.")

    except Exception as e:
        print(f"❌ ChromaDB 삭제 중 에러 발생: {e}")


    # ---------------------------------------------------------
    # 2. Neo4j 데이터 삭제 (노드는 살리고 엣지만 제거!)
    # ---------------------------------------------------------
    try:
        # 💡 핵심 변경: (:TestAnchor) 노드 자체는 놔두고, 거기 연결된 관계선 [r]만 매칭해서 DELETE 합니다.
        query = "MATCH (:TestAnchor)-[r]-() DELETE r"
        
        with neo4j_utils.driver.session() as session:
            result = session.run(query)
            counters = result.consume().counters
            
            deleted_edges = counters.relationships_deleted
            
            if deleted_edges > 0:
                print(f"✅ Neo4j: TestAnchor에 연결된 엣지 {deleted_edges}개 삭제 완료! (노드는 안전하게 유지됨)")
            else:
                print("⚠️ Neo4j: 삭제할 테스트 엣지가 없습니다.")
                
    except Exception as e:
        print(f"❌ Neo4j 삭제 중 에러 발생: {e}")

    print("\n✨ 테스트 데이터(엣지) 초기화가 완료되었습니다!")

if __name__ == "__main__":
    delete_test_data()