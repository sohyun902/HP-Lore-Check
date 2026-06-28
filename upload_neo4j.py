import os
import ast
import pandas as pd
import numpy as np
from neo4j import GraphDatabase

# ==========================================
# 1. Neo4j DB 연결 정보 설정
# ==========================================
URI = os.getenv("NEO4J_URI")
USER = os.getenv("NEO4J_USER")
PASSWORD = os.getenv("NEO4J_PASSWORD")

# ==========================================
# 2. 데이터 파일 경로 설정 (스크립트와 같은 폴더에 있다고 가정)
# ==========================================
NODES_CSV_PATH = './Neo4j_backup/neo4j_nodes.csv'
RELATIONSHIPS_CSV_PATH = './Neo4j_backup/neo4j_relationships.csv'

# ==========================================
# 3. 데이터 정제용 헬퍼 함수
# ==========================================
def is_safe_nan(value):
    """리스트나 배열 구조가 들어와도 에러 없이 안전하게 NaN 여부를 판별합니다."""
    if isinstance(value, (list, dict, tuple, set, np.ndarray)):
        return False
    try:
        return pd.isna(value)
    except ValueError:
        return False

def parse_and_clean_properties(prop_string):
    """문자열 형태의 딕셔너리를 파싱하고 내부의 불필요한 결측치(nan)를 완전히 청소합니다."""
    if is_safe_nan(prop_string):
        return {}

    properties = {}
    if isinstance(prop_string, str):
        if prop_string.strip() in ("", "{}", "nan", "NaN"):
            return {}
        try:
            properties = ast.literal_eval(prop_string.strip())
        except (ValueError, SyntaxError):
            return {}
    elif isinstance(prop_string, dict):
        properties = prop_string

    if isinstance(properties, dict):
        cleaned = {}
        for k, v in properties.items():
            if is_safe_nan(v):
                continue
            if isinstance(v, str) and (v.lower() == 'nan' or v.strip() == ''):
                continue
            cleaned[k] = v
        return cleaned

    return {}

# ==========================================
# 4. Neo4j 데이터 적재 함수
# ==========================================
def create_node(session, node_data):
    if is_safe_nan(node_data.get('id')):
        return

    node_id = int(node_data['id'])
    properties = parse_and_clean_properties(node_data.get('properties', '{}'))
    node_label = node_data.get('labels')

    # 라벨이 nan이거나 비어있으면, 라벨 없이 id만으로 노드 생성
    if is_safe_nan(node_label) or str(node_label).strip().lower() in ('nan', ''):
        query = "MERGE (n {id: $node_id}) SET n += $properties"
    else:
        clean_label = str(node_label).strip()
        query = f"MERGE (n:{clean_label} {{id: $node_id}}) SET n += $properties"

    session.run(query, node_id=node_id, properties=properties)

def create_relationship(session, rel_data):
    if is_safe_nan(rel_data.get('start_node_id')) or is_safe_nan(rel_data.get('end_node_id')):
        return

    source_id = int(rel_data['start_node_id'])
    target_id = int(rel_data['end_node_id'])

    rel_type = rel_data.get('type')
    if is_safe_nan(rel_type) or str(rel_type).strip().lower() in ('nan', ''):
        rel_type = "RELATED_TO"
    else:
        rel_type = str(rel_type).strip()

    properties = parse_and_clean_properties(rel_data.get('properties', '{}'))

    # 원본 갯수 유지를 위해 CREATE 사용
    query = (
        "MATCH (a {id: $source_id}), (b {id: $target_id}) "
        f"CREATE (a)-[r:{rel_type}]->(b) SET r += $properties"
    )
    session.run(query, source_id=source_id, target_id=target_id, properties=properties)

# ==========================================
# 5. 메인 실행 파이프라인
# ==========================================
def main():
    # 데이터 파일 존재 여부 확인
    if not os.path.exists(NODES_CSV_PATH) or not os.path.exists(RELATIONSHIPS_CSV_PATH):
        print("에러: CSV 파일을 찾을 수 없습니다. 스크립트와 같은 폴더에 파일을 위치시켜주세요.")
        return

    try:
        # Pandas로 CSV 읽기
        nodes_df = pd.read_csv(NODES_CSV_PATH)
        relationships_df = pd.read_csv(RELATIONSHIPS_CSV_PATH)

        # 데이터 구조 확인용 출력 (Colab의 display 대신 print 사용)
        print("데이터 로드 성공")
        print(f"- 노드 데이터: {len(nodes_df)}행")
        print(f"- 관계 데이터: {len(relationships_df)}행\n")
        
        # Neo4j Driver 연결
        print("Neo4j 데이터베이스에 연결 중...")
        driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))
        
        with driver.session() as session:
            # 1. 기존 데이터 삭제
            print("기존 데이터 정리 중...")
            session.run("MATCH (n) DETACH DELETE n")

            # 2. 노드 적재
            print("노드 데이터 로딩 시작...")
            for idx, row in nodes_df.iterrows():
                create_node(session, row.to_dict())
            print(f"- 성공적으로 {len(nodes_df)}개 노드 행을 처리했습니다.")

            # 3. 관계 적재
            print("관계 데이터 로딩 시작...")
            for idx, row in relationships_df.iterrows():
                create_relationship(session, row.to_dict())
            print(f"- 성공적으로 {len(relationships_df)}개 관계 행을 처리했습니다.")

        print("\n그래프 빌드가 성공적으로 완료되었습니다.")

    except Exception as e:
        print(f"\n실행 중 에러 발생: {e}")
    finally:
        # 드라이버 안전하게 종료
        if 'driver' in locals():
            driver.close()
            print("Neo4j 연결이 안전하게 종료되었습니다.")

if __name__ == "__main__":
    main()