from neo4j import GraphDatabase

URI = "neo4j+s://3b631dc0.databases.neo4j.io"
USER = "3b631dc0"
PASSWORD = "59-ytAZ0wHJ7F1m32IvDHVd0Mkiu6JEOU-sdSBh0ePo"

driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))

# ========================================================
# 초기 데이터 로딩 함수들 (노드, 엣지, 매핑 정보)
# ========================================================

def get_node_labels():
    with driver.session() as session:
        result = session.run("CALL db.labels()")
        return [record["label"] for record in result]

def get_relationship_types():
    with driver.session() as session:
        result = session.run("CALL db.relationshipTypes()")
        return [record["relationshipType"] for record in result]

def get_node_names_by_label(label_name):
    query = f"MATCH (n:{label_name}) RETURN n.name AS name ORDER BY name"
    with driver.session() as session:
        result = session.run(query)
        return [record['name'] for record in result]

def get_family_descriptions():
    query = """
        MATCH ()-[r:HAS_FAMILY]->()
        RETURN DISTINCT r.description AS description
        ORDER BY description
    """
    with driver.session() as session:
        result = session.run(query)
        return [record['description'] for record in result]

node_labels = []
edge_types = []
character_list = []
organization_list = []
item_list = []
distinct_family_descriptions = []


def refresh_cached_metadata():
  global node_labels, edge_types, character_list, organization_list, item_list, distinct_family_descriptions
  node_labels[:] = get_node_labels()
  edge_types[:] = get_relationship_types()
  character_list[:] = get_node_names_by_label('Character')
  organization_list[:] = get_node_names_by_label('Organization')
  item_list[:] = get_node_names_by_label('Item')
  distinct_family_descriptions[:] = get_family_descriptions()
  return {
    "node_labels": node_labels,
    "edge_types": edge_types,
    "character_list": character_list,
    "organization_list": organization_list,
    "item_list": item_list,
    "distinct_family_descriptions": distinct_family_descriptions,
  }

# ========================================================
# Neo4j 검증 쿼리 함수들
# ========================================================

# 캐릭터가 죽었는지 확인하는 함수
def death_check(character_name): 
  query = """
        MATCH (c:Character {name: $char_name})-[:DIED_IN_EVENT]->(e:Event)
        RETURN e.event_id AS event_id,
               e.movie_index AS m_idx,
               e.event_index AS e_idx
        LIMIT 1
    """
  with driver.session() as session:
    result = session.run(query, char_name = character_name)
    record = result.single()

    if record:
      return True, dict(record)
    return False, None


# 아이템의 현재 소유자를 확인하는 함수
def check_item_owner(item_name): 
  query = """
        MATCH (i: Item {name: $item_name})-[:HELD_IN_EVENT]->(e:Event)
        MATCH (c:Character)-[r:OWNED_AT_EVENT]->(e)
        
        WHERE toLower(coalesce(r.item_name, '')) = toLower(coalesce(i.name, ''))
        OR toLower(coalesce(r.item_name, '')) = toLower(coalesce(i.original_extracted, ''))

        RETURN
            c.name AS owner_name,
            r.item_name AS matched_item,
            e.event_id AS event_id,
            e.movie_index AS m_idx,
            e.event_index AS e_idx
        ORDER BY e.movie_index DESC, e.event_index DESC
        LIMIT 1
    """
  with driver.session() as session:
    result = session.run(query, item_name = item_name)
    record = result.single()

    if record:
      return dict(record)
    return None


# 아이템의 현재 상태를 확인하는 함수
def check_item_status(item_name): 
  query = """
        MATCH (i:Item {name: $item_name})-[r:STATUS_CHANGED_IN_EVENT]->(e:Event)
        RETURN r.status AS status,
               r.description AS description,
               e.event_id AS event_id,
               e.movie_index AS m_idx,
               e.event_index AS e_idx
        ORDER BY e.movie_index DESC, e.event_index DESC
        LIMIT 1
    """
  with driver.session() as session:
    result = session.run(query, item_name = item_name)
    record = result.single()

    if record:
      return dict(record)
    return None

# 두 캐릭터 간의 가족 관계를 확인하는 함수
def check_family_relationship(character1_name, character2_name): 
    query = """
        MATCH (a:Character {name: $char_a})-[r:HAS_FAMILY]-(b:Character {name: $char_b})
        RETURN r.description AS description, a.name AS a_name, b.name AS b_name
        LIMIT 1
    """
    with driver.session() as session:
        result = session.run(query, char_a=character1_name, char_b=character2_name)
        record = result.single()

        if record:
            return dict(record)
        return None


# 캐릭터가 특정 조직에 속해 있는지 확인하는 함수
def check_loyalty_status(character_name, organization_name): 
    query = """
        MATCH (c:Character {name: $char_name})
        MATCH (o:Organization {name: $org_name})
        OPTIONAL MATCH (c)-[l:LOYAL_TO]->(o)
        OPTIONAL MATCH (c)-[m:MEMBER_OF]->(o)
        OPTIONAL MATCH (e_left:Event {event_id: m.left_at})
        RETURN EXISTS((c)-[:LOYAL_TO]->(o)) AS is_loyal,
               m.status AS membership_status,
               e_left.movie_index AS left_m_idx,
               e_left.event_index AS left_e_idx
    """
    with driver.session() as session:
        result = session.run(query, char_name=character_name, org_name=organization_name)
        record = result.single()

        if record:
            return dict(record)

        return {"is_loyal": False, "membership_status": None, "left_m_idx": None, "left_e_idx": None}


# 두 캐릭터 간의 가장 최근 상호작용 이벤트 ID를 확인하는 함수
def get_latest_interaction_id_by_nuance(src_name, tgt_name):
  query = """
    MATCH (s:Character {name: $src})-[r:INTERACTED_IN {with_whom: $tgt}]->(e:Event)
    RETURN e.movie_index AS movie_index, e.event_index AS event_index
    ORDER BY e.movie_index DESC, e.event_index DESC
    LIMIT 1
  """
  reverse_query = """
    MATCH (s:Character {name: $src})-[r:INTERACTED_IN {with_whom: $tgt}]->(e:Event)
    RETURN e.movie_index AS movie_index, e.event_index AS event_index
    ORDER BY e.movie_index DESC, e.event_index DESC
    LIMIT 1
  """

  with driver.session() as session:
    result = session.run(query, src=src_name, tgt=tgt_name)
    record = result.single()

    if not record:
      result = session.run(reverse_query, src=tgt_name, tgt=src_name)
      record = result.single()

  if not record:
    return None, None

  return record['movie_index'], record['event_index']
