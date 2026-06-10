import neo4j_utils
import ChromaDB_utils
from name_mappings import name_mapping_dict, item_mapping_dict

# 인물이 이벤트에 참여함
def create_participated_in_event(character_name: str):
    query = """
        MERGE (c:Character {name: $char_name})
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
        MERGE (c)-[r:PARTICIPATED_IN_EVENT]->(e)
        RETURN c.name
    """
    with neo4j_utils.driver.session() as session:
        session.run(query, char_name=character_name)

# 조직이 이벤트에 참여함
def create_involves_org(organization_name: str):
    query = """
        MERGE (o:Organization {name: $org_name})
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
        MERGE (e)-[r:INVOLVES_ORG]->(o)
        RETURN o.name
    """
    with neo4j_utils.driver.session() as session:
        session.run(query, org_name=organization_name)

# 인물의 사망 업데이트
def update_character_death_status(character_name: str, movie_index: int, event_index: int):
    """DEATH_CLAIM 성공 시: 캐릭터를 Event가 아닌 TestAnchor 노드와 연결"""
    query = """
        MATCH (c:Character {name: $char_name})
        //  Event 대신 완전히 별개인 TestAnchor 노드를 매칭합니다. (인덱스는 고정)
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
        MERGE (c)-[r:DIED_IN_EVENT]->(e)
        RETURN c.name AS name
    """
    with neo4j_utils.driver.session() as session:
        result = session.run(query, char_name=character_name)
        return result.single() is not None

# 아이템의 상태 업데이트   
def update_item_status_change(item_name: str, status_value: str, movie_index: int, event_index: int):
    """ITEM_STATUS_CLAIM 성공 시: 아이템의 상태 변화를 TestAnchor 노드에 기록"""
    query = """
        MATCH (i:Item {name: $item_name})
        // TestAnchor 노드를 타겟팅합니다.
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
        MERGE (i)-[r:STATUS_CHANGED_IN_EVENT]->(e)
        SET r.status = $status_value,
            r.description = $desc
        RETURN i.name AS name
    """
    description = f"PIPELINE TEST EFFECTIVE AT UNIQUE TEST NODE (Original Request: M{movie_index}-E{event_index})."
    with neo4j_utils.driver.session() as session:
        result = session.run(query, item_name=item_name, status_value=status_value, desc=description)
        return result.single() is not None

def update_item_ownership_at_event(character_name: str, item_name: str, is_transfer: bool = False):
    """OWNERSHIP_CLAIM 성공 시: OWNED_AT_EVENT와 HELD_IN_EVENT를 양방향 오버레이"""
    query = """
        MATCH (c:Character {name: $char_name})
        MATCH (i:Item {name: $item_name})
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
        
        // 1. 캐릭터가 해당 이벤트에서 아이템을 소유함 기록
        MERGE (c)-[r1:OWNED_AT_EVENT]->(e)
        SET r1.item_name = $item_name,
            r1.is_transfer = $is_transfer
        
        // 2. 아이템이 해당 이벤트에서 인물에게 쥐어져 있음 기록
        MERGE (i)-[r2:HELD_IN_EVENT]->(e)
        
        RETURN c.name
    """
    with neo4j_utils.driver.session() as session:
        result = session.run(query, char_name=character_name, item_name=item_name, is_transfer=is_transfer)
        return result.single() is not None

# 인물의 소속 상태 업데이트
def update_affiliation_status(character_name: str, organization_name: str, status_value: str, movie_index: int, event_index: int):
    # 실제 타임라인 데이터와 섞이지 않도록 가짜 이벤트 코드 부여
    test_event_code = "M999-E999-TEST"
    MATCH_BLOCK = """
        MATCH (c:Character {name: $char_name})
        MATCH (o:Organization {name: $org_name})
    """

    if status_value == "Newly_Join":
        query = MATCH_BLOCK + """
            MERGE (c)-[r:MEMBER_OF]->(o)
            SET r.status = 'Active',
                r.joined_at = $event_code
            RETURN c.name
        """
    elif status_value == "Left":
        query = MATCH_BLOCK + """
            MERGE (c)-[r:MEMBER_OF]->(o)
            SET r.status = 'Former',
                r.left_at = $event_code
            RETURN c.name
        """
    else:
        return False

    with neo4j_utils.driver.session() as session:
        result = session.run(query, char_name=character_name, org_name=organization_name, event_code=test_event_code)
        return result.single() is not None

def create_membership_history_edge(character_name:str, status_value: str):
    MATCH_BLOCK = """
        MATCH (c:Character {name: $char_name})
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
    """

    if status_value == "Newly_Join":
        query = MATCH_BLOCK + "MERGE (c)-[:JOINED_ORG_IN]->(e) RETURN c.name"
    elif status_value == "Left":
        query = MATCH_BLOCK + "MERGE (c)-[:LEFT_ORG_IN]->(e) RETURN c.name"
    else:
        return
    
    with neo4j_utils.driver.session() as session:
        session.run(query, char_name=character_name)

def create_interaction_edges(source_char: str, target_char: str, description_text: str):
    query = """
        MATCH (s:Character {name: $source})
        MATCH (t:Character {name: $target})
        MATCH (e:TestAnchor {movie_index: 999, event_index: 999})
        
        // 1. 상호작용 주체 관계 생성 및 명세 주입
        MERGE (s)-[r1:INTERACTED_IN]->(e)
        SET r1.with_whom = $target,
            r1.description = $desc
            
        // 2. 상호작용 대상 관계 생성
        MERGE (t)-[r2:TARGET_OF_INTERACTION_IN]->(e)
        RETURN s.name
    """
    with neo4j_utils.driver.session() as session:
        session.run(query, source=source_char, target=target_char, desc=description_text)


def execute_db_timeline_update(claims_reports: list, active_characters: list, mentioned_characters: list,active_organizations: list, active_items: list, movie_index: int, event_index: int, original_scenario_text: str) -> dict:
    """
    최종 결과 리포트 중 특정 클레임들을 필터링하여 Neo4j 실시간 업데이트 수행 (일괄 반영 파이프라인)
    """
    success_counts = {"DEATH_CLAIM": 0, "ITEM_STATUS_CLAIM": 0, "AFFILIATION_CLAIM": 0, "OWNERSHIP_CLAIM": 0, "RELATIONSHIP_CLAIM": 0}
    
    for char in active_characters:
        normalized_char = name_mapping_dict.get(char, char)
        char_merge_query = "MERGE (c:Character {name: $char_name}) RETURN c.name" # 캐릭터 노드가 존재하지 않으면 생성
        with neo4j_utils.driver.session() as session:
            session.run(char_merge_query, char_name=normalized_char)
        create_participated_in_event(normalized_char)

    for char in mentioned_characters:
        normalized_char = name_mapping_dict.get(char, char)
        char_merge_query = "MERGE (c:Character {name: $char_name}) RETURN c.name" 
        with neo4j_utils.driver.session() as session:
            session.run(char_merge_query, char_name=normalized_char)

    for org in active_organizations:
        org_merge_query = "MERGE (o:Organization {name: $org_name}) RETURN o.name" # 조직 노드가 존재하지 않으면 생성
        with neo4j_utils.driver.session() as session:
            session.run(org_merge_query, org_name=org)
        create_involves_org(org)
        
    for item in active_items:
        normalized_item = item_mapping_dict.get(item, item)
        item_merge_query = "MERGE (i:Item {name: $item_name}) RETURN i.name" # 아이템 노드가 존재하지 않으면 생성
        with neo4j_utils.driver.session() as session:
            session.run(item_merge_query, item_name=normalized_item)

    deaths_list = []
    relationship_claims = []
    ownership_claims = []
    item_status_claims = []

    for report in claims_reports:
        c_type = report.get("claim")
        subject = report.get("subject")
        target = report.get("target")
        validation_res = report.get("result", {})
        status_value = report.get("status_value")
        
        # 이름 정규화 매핑 적용
        normalized_subject = name_mapping_dict.get(subject, subject)
        normalized_target = name_mapping_dict.get(target, target) if target else None

        # 1. DEATH_CLAIM 처리
        if c_type == "DEATH_CLAIM":
            updated = update_character_death_status(normalized_subject, movie_index, event_index)
            if updated:
                success_counts["DEATH_CLAIM"] += 1
                deaths_list.append(normalized_subject)

        # 2. ITEM_STATUS_CLAIM 처리
        elif c_type == "ITEM_STATUS_CLAIM" and status_value in ["Damaged", "Destroyed", "Repaired"]:
            updated = update_item_status_change(normalized_subject, status_value, movie_index, event_index)
            if updated:
                success_counts["ITEM_STATUS_CLAIM"] += 1
                item_status_claims.append({
                    "item_name": normalized_subject,
                    "status": status_value
                })
       
        # 3. OWNERSHIP_CLAIM 처리
        elif c_type == "OWNERSHIP_CLAIM":
            if normalized_target:
                is_transfer_flag = (validation_res.get("status") == "CONFLICT")
                updated = update_item_ownership_at_event(
                    character_name = normalized_subject, 
                    item_name = normalized_target, 
                    is_transfer=is_transfer_flag)
                if updated:
                    success_counts["OWNERSHIP_CLAIM"] += 1
                    ownership_claims.append({
                        "item_name": normalized_target,
                        "current_owner": normalized_subject,
                        "previous_owner": "",
                        "is_transfer": is_transfer_flag
                    })
        
        # 4. AFFILIATION_CLAIM 처리
        elif c_type == "AFFILIATION_CLAIM" and status_value in ["Newly_Join", "Left"]:
            updated = update_affiliation_status(normalized_subject, normalized_target, status_value, movie_index, event_index)
            create_membership_history_edge(normalized_subject, status_value)
            if updated:
                success_counts["AFFILIATION_CLAIM"] += 1
        
        # 5. RELATIONSHIP_CLAIM 처리
        elif c_type == "RELATIONSHIP_CLAIM":
            if normalized_target:
                create_interaction_edges(
                    source_char=normalized_subject,
                    target_char=normalized_target,
                    description_text=status_value
                )
                success_counts["RELATIONSHIP_CLAIM"] += 1

            relationship_claims.append({
                "source_character": normalized_subject,
                "target_character": normalized_target,
                "interaction_description": status_value
            })

    # ChromaDB 업데이트
    try:
        chroma_key = f"movie_{movie_index}_event_{event_index}"
        collection = ChromaDB_utils.get_plot_collection()

        upsert_docs = []
        upsert_metas = []
        upsert_ids = []

        def build_base_meta(doc_type_val):
            return {
                "neo4j_id": "TestAnchor_M999_E999",
                "movie_index": movie_index,
                "movie_title": f"Pipeline Realtime Movie {movie_index}",
                "event_index": event_index,
                "doc_type": doc_type_val,
                "location": "",
                "participants": " | ".join(active_characters),
                "items": " | ".join(active_items),
                "deaths": " | ".join(deaths_list),
                "has_deaths": len(deaths_list) > 0,
            }
        
        summary_body = original_scenario_text.strip()
        upsert_docs.append(summary_body)
        upsert_metas.append({
            **build_base_meta("summary"),
            "source_character": "",
            "target_character": "",
            "item_name": ""
        })
        upsert_ids.append(f"{chroma_key}_summary")

        for idx, rel in enumerate(relationship_claims):
            desc = rel.get("interaction_description", "")
            if desc:
                upsert_docs.append(desc)
                upsert_metas.append({
                    **build_base_meta("relationship"),
                    "source_character": rel.get("source_character", ""),
                    "target_character": rel.get("target_character", ""),
                    "item_name": ""
                })
                upsert_ids.append(f"{chroma_key}_rel_{idx}")

        for idx, own in enumerate(ownership_claims):
            i_name = own.get("item_name", "")
            curr = own.get("current_owner", "")
            text = f"{i_name} is owned by {curr}."
            upsert_docs.append(text)
            upsert_metas.append({
                **build_base_meta("ownership"),
                "source_character": own.get("previous_owner", ""),
                "target_character": curr,
                "item_name": i_name
            })
            upsert_ids.append(f"{chroma_key}_own_{idx}")

        for idx, stat in enumerate(item_status_claims):
            i_name = stat.get("item_name", "")
            st_val = stat.get("status", "")
            text = f"{i_name} status changed to: {st_val}."
            upsert_docs.append(text)
            upsert_metas.append({
                **build_base_meta("item_status"),
                "source_character": "",
                "target_character": "",
                "item_name": i_name
            })
            upsert_ids.append(f"{chroma_key}_status_{idx}")
        
        if deaths_list:
            text = f"{', '.join(deaths_list)} died in this event."
            upsert_docs.append(text)
            upsert_metas.append({
                **build_base_meta("death"),
                "source_character": "",
                "target_character": "",
                "item_name": ""
            })
            upsert_ids.append(f"{chroma_key}_death")
        
        if upsert_docs:
            collection.upsert(
                ids=upsert_ids,
                documents=upsert_docs,
                metadatas=upsert_metas
            )
    except Exception as e:
        print(f"Error during ChromaDB upsert: {e}")

    return success_counts