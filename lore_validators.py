from functools import lru_cache

from scipy.special import softmax
from sentence_transformers import CrossEncoder

from neo4j_utils import (
  driver, character_list, organization_list, item_list,
  death_check, check_item_owner, check_item_status, check_family_relationship, check_loyalty_status, get_latest_interaction_id_by_nuance)

from name_mappings import name_mapping_dict, item_mapping_dict
from ChromaDB_utils import search_nuance_by_indices, search_personality_by_name 

NLI_MODEL_NAME = "cross-encoder/nli-deberta-v3-small"
THRESHOLD = 0.85

@lru_cache(maxsize=1)
def _get_nli_model():
  return CrossEncoder(NLI_MODEL_NAME)


def _extract_top_documents(results):
  documents = results.get('documents') if results else None
  if not documents or not documents[0]:
    return []
  return [document for document in documents[0] if document]


def evaluate_contradiction(query: str, top_docs: list) -> tuple:
  """
  사용자 쿼리와 검색된 문서를 비교하여 설정 충돌 여부와
  최대 모순 확률을 반환
  """
  if not top_docs:
    return True, 0.0

  pairs = [(query, document) for document in top_docs]
  raw_scores = _get_nli_model().predict(pairs)
  probs = softmax(raw_scores, axis=1)
  contradiction_probs = probs[:, 0].tolist()
  max_contradiction = max(contradiction_probs)
  predicted = max_contradiction < THRESHOLD

  return predicted, max_contradiction

# ========================================================
# 검증 로직 함수들
# ========================================================

def verify_death_logic(character_name):
  is_dead, event_info = death_check(character_name)

  if is_dead:
    return {
      "status": "CONFLICT",
      "message": f"{character_name}은(는) {event_info['event_id']} 이벤트에서 사망했습니다.",
      "event_info": event_info
    }
  else:
    return {"status": "SUCCESS" }

def verify_ownership_logic(subject, item_name):
  actual_owner_info = check_item_owner(item_name)

  if actual_owner_info is None:
    return {"status": "UNKNOWN"}

  db_owner = actual_owner_info['owner_name']

  if subject == db_owner:
    return {"status": "SUCCESS"}
  else:
    return {
            "status": "WARNING",
            "message": f"문장에서는 {subject}이(가) 사용하지만, 현재 소유자는 {db_owner}입니다.",
            "db_owner": db_owner,
            "last_event": actual_owner_info['event_id']
        }

def verify_item_usability(item_name):
  status_info = check_item_status(item_name)

  if status_info is None:
    return {"is_usable": True, "status": "SUCCESS", "message": f"'{item_name}'의 상태 정보가 없습니다.", "detail": None}

  current_status = status_info['status']

  if current_status == 'Destroyed':
    return {
        "is_usable": False,
        "status": "CONFLICT",
        "message": f"'{item_name}'은(는) 이미 파괴되었습니다.\n파괴 시점: {status_info['event_id']}\n설명: {status_info['description']}",
        "detail": status_info['description']
    }

  if current_status == 'Damaged':
    return {
        "is_usable": True,
        "status": "WARNING",
        "message": f"[개연성 경고] '{item_name}'은(는) 손상된 상태입니다.\n설명: {status_info['description']}",
        "detail": status_info['description']
    }

  return {"is_usable": True, "status": "SUCCESS"}

def verify_family_relationship(character1_name, character2_name, expected_description):
    relationship_info = check_family_relationship(character2_name, character1_name)

    if relationship_info:
        if relationship_info['description'] == expected_description:
            return {"status": "SUCCESS" }
        else:
            return {
                "status": "CONFLICT",
                "message": f"{character1_name}과 {character2_name} 사이에 문장에서 언급된 관계 '{expected_description}'와(과) 실제 관계 '{relationship_info['description']}'이(가) 일치하지 않습니다.",
                "actual_relationship": relationship_info['description'],
                "expected_relationship": expected_description
            }
    else:
        return {
            "status": "CONFLICT",
            "message": f"{character1_name}과 {character2_name} 사이에 알려진 가족 관계가 없습니다."
        }

def verify_loyalty_status(character_name, organization_name, status):
    info = check_loyalty_status(character_name, organization_name)

    is_loyal = info['is_loyal']
    membership_status = info['membership_status']
    left_m_idx = info['left_m_idx']
    left_e_idx = info['left_e_idx']

    if not is_loyal:
        if status == 'Newly_Join':
            return {"status": "SUCCESS"}
        return {
            "status": "CONFLICT",
            "message": f"'{character_name}'은(는) '{organization_name}'에 소속된 기록이 없습니다."
        }

    if membership_status == 'Former':
        if status == "Active" or status == "Left":
          return {
            "status": "CONFLICT",
            "message": f"'{character_name}'은(는) '{organization_name}'의 멤버였으나, 현재는 이미 탈퇴(Former) 상태입니다.",
            "left_at": f"M{left_m_idx}-E{left_e_idx}"
        }
        return {"status": "SUCCESS"}
    
    elif membership_status == 'Active':
      if status == 'Former':
        return {
                "status": "WARNING",
                "message": f"'{character_name}'이(가) '{organization_name}'을 탈퇴했다는 기록이 존재하지 않습니다."
                }
      elif status == "Newly_Join":
        return {
                "status": "WARNING",
                "message": f"'{character_name}'이(가) '{organization_name}'에 이미 소속된 상태입니다."
                }
    return {"status": "SUCCESS"}

def calculate_relationship_nuance(character1_name, character2_name, query):
    movie_index, event_index = get_latest_interaction_id_by_nuance(character1_name, character2_name)
    if not movie_index or not event_index:
        return {"status": "UNKNOWN", "message": f"{character1_name}과 {character2_name} 사이의 최근 상호작용을 찾지 못했습니다."}

    results = search_nuance_by_indices(query, movie_index, event_index, character1_name, character2_name)
    top_docs = _extract_top_documents(results)
    if not top_docs:
        return {"status": "UNKNOWN", "message": f"{character1_name}과 {character2_name}의 뉘앙스 문서를 찾지 못했습니다."}

    predicted, max_contradiction = evaluate_contradiction(query, top_docs)
    if predicted:
        return {
            "status": "SUCCESS",
            "message": f"{character1_name}과 {character2_name} 사이의 관계 묘사는 기존 문서와 충돌하지 않습니다.",
            "contradiction_score": max_contradiction,
            "evidence": top_docs[0]
        }

    return {
        "status": "WARNING",
        "message": f"{character1_name}과 {character2_name} 사이의 관계 묘사가 기존 설정과 충돌할 가능성이 {max_contradiction * 100:.2f}% 입니다.",
        "contradiction_score": max_contradiction,
        "evidence": top_docs[0],
    }
       

def calculate_personality_consistency(character_name, query):
  results = search_personality_by_name(query, character_name)
  top_docs = _extract_top_documents(results)

  if not top_docs:
    return {"status": "UNKNOWN", "message": f"{character_name}의 성격 문서를 찾지 못했습니다."}

  predicted, max_contradiction = evaluate_contradiction(query, top_docs)
  if predicted:
    return {
      "status": "SUCCESS",
      "message": f"{character_name}의 성격 묘사는 기존 문서와 충돌하지 않습니다.",
      "contradiction_score": max_contradiction,
      "evidence": top_docs[0],
    }

  return {
    "status": "WARNING",
    "message": f"{character_name}의 성격 묘사가 기존 설정과 충돌할 가능성이 {max_contradiction * 100:.2f}% 입니다.",
    "contradiction_score": max_contradiction,
    "evidence": top_docs[0],
  }

# ========================================================
# LLM 추출 결과를 기반으로 한 전체 검증 파이프라인 함수들
# ========================================================

def validation_on_entities(entities_json):
  reports = []

  for entity in entities_json:
    name = entity.get('name')
    entity_type = entity.get('type')
    canon = entity.get('is_canon')
    mention_context = entity.get('mention_context', 'ACTIVE') # 기본적으로 ACTIVE라고 가정

    current_report_entry = {"entity": name, "entity_type": entity_type, "mention_context": mention_context}

    original_name_for_report = name
    if entity_type == 'CHARACTER' and name in name_mapping_dict: # 명칭 매핑
        name = name_mapping_dict[name]
        current_report_entry['entity'] = name
        if name not in character_list:
            canon = False
        else:
            canon = True
        reports.append({"entity": original_name_for_report, "result": {"status": "INFO", "message": f"'{original_name_for_report}'이(가) '{name}'(으)로 매핑되었습니다."}})

    elif entity_type == 'ITEM' and name in item_mapping_dict: # 아이템 명칭 매핑
      name = item_mapping_dict[name]
      current_report_entry['entity'] = name
      if name not in item_list:
        canon = False
      else:
        canon = True
      reports.append({"entity": original_name_for_report, "result": {"status": "INFO", "message": f"'{original_name_for_report}'이(가) '{name}'(으)로 매핑되었습니다."}})
    
    elif canon: # 2차 검증
      if entity_type == 'CHARACTER' and name not in character_list:
        canon = False
      elif entity_type == 'ORGANIZATION' and name not in organization_list:
        canon = False
      elif entity_type == 'ITEM' and name not in item_list:
        canon = False

    if not canon: # DB에 없는 명칭 등장
      current_report_entry["result"] = {
            "status": "WARNING",
            "message": f"'{name}'은(는) 기존에 존재하는 이름이 아닙니다."
          }
      reports.append(current_report_entry)
    else:
      if entity_type == "CHARACTER":
        if mention_context == "PAST_DEATH_MENTION": # 캐릭터가 과거에 죽었다고 언급
          is_dead, event_info = death_check(name)
          if is_dead: # 실제로 죽었다면
            current_report_entry["result"] = {"status": "SUCCESS"}
          else: # 죽은 인물이 아니라면
            current_report_entry["result"] = {"status": "CONFLICT", "message": f"'{name}'은(는) 사망하지 않았음에도 사망한 것으로 언급되었습니다."}
        else: # 죽음을 언급하지 않음
          res = verify_death_logic(name) 
          if res['status'] == 'CONFLICT': # 실제로 죽었다면
            if mention_context == 'ACTIVE': # 입력 문장에서 ACTIVE 상태일 경우
                current_report_entry["result"] = {
                    "status": "CONFLICT",
                    "message": res['message'],
                    "event_info": res.get('event_info')
                }
            else: # 단순 언급이라면
                current_report_entry["result"] = {
                    "status": "SUCCESS"
                }
          else:
            current_report_entry["result"] = res

      elif entity_type == "ITEM":
        if mention_context == "PAST_DESTRUCTION_MENTION": # 아이템이 과거에 파괴되었다고 언급
          status_info = check_item_status(name)
          if status_info and status_info['status'] == 'Destroyed': # 실제로 파괴되었다면
            current_report_entry["result"] = {"status": "SUCCESS"}
          else: # 파괴되지 않았다면
            current_report_entry["result"] = {"status": "CONFLICT", "message": f"'{name}'은(는) 파괴되지 않았음에도 파괴된 것으로 언급되었습니다."}
        else: # 파괴를 언급하지 않음
          res = verify_item_usability(name)
          if res['status'] == 'CONFLICT': # 실제로 파괴되었다면
            if mention_context == 'ACTIVE': # 입력 문장에서 ACTIVE 상태일 경우
                current_report_entry["result"] = {
                    "status": "CONFLICT",
                    "message": res['message'],
                    "detail": res.get('detail')
                }
            else: # 단순 언급이라면
                current_report_entry["result"] = {
                    "status": "SUCCESS"
                }
          else:
            current_report_entry["result"] = res

      if 'result' not in current_report_entry:
          current_report_entry["result"] = {"status": "SUCCESS"}

      reports.append(current_report_entry)
  return reports

def validation_on_claims(claims_json, original_sentence):
  reports = []

  def append_raw_claim(claim, message=None):
    reports.append({
      "claim": claim.get('claim_type'),
      "subject": claim.get('subject'),
      "target": claim.get('target'),
      "status_value": claim.get('status_value'),
      "result": {"status": "INFO", "message": message}
    })

  for claim in claims_json:
    c_type = claim.get('claim_type')
    subject = claim.get('subject')
    target = claim.get('target')

    # name_mapping_dict를 사용하여 subject와 target을 정규화
    normalized_subject = name_mapping_dict.get(subject, subject)
    normalized_target = name_mapping_dict.get(target, target) if target else None

    # TEMP: 데이터 원본 덮어씌우기
    if c_type in ["RELATIONSHIP_CLAIM", "PERSONALITY_CLAIM"]:
      claim['status_value'] = original_sentence

    # 아이템 소유 검증
    if c_type == "OWNERSHIP_CLAIM":
      res = verify_ownership_logic(normalized_subject, normalized_target)
      reports.append({
                "claim": c_type, 
                "subject": normalized_subject, 
                "target": normalized_target, 
                "status_value": claim.get('status_value'), 
                "result": res
            })

    # 가족 관계 검증
    elif c_type == "FAMILY_CLAIM":
      description = claim.get('status_value')
      res = verify_family_relationship(normalized_subject, normalized_target, description)
      reports.append({
                "claim": c_type, 
                "subject": normalized_subject, 
                "target": normalized_target, 
                "status_value": description, 
                "result": res
            })

    # 소속 상태 검증
    elif c_type == "AFFILIATION_CLAIM":
      status = claim.get('status_value')
      res = verify_loyalty_status(normalized_subject, normalized_target, status)
      if status == 'Left' and res.get('status') == 'SUCCESS':
        append_raw_claim(claim, message = f"'{normalized_subject}'이(가) '{normalized_target}'에서 탈퇴한 것으로 기록됩니다.")
      elif status == 'Newly_Join' and res.get('status') == 'SUCCESS':
        append_raw_claim(claim, message = f"'{normalized_subject}'이(가) '{normalized_target}'에 새로 가입한 것으로 기록됩니다.")
      else:
        reports.append({
                    "claim": c_type, 
                    "subject": normalized_subject, 
                    "target": normalized_target, 
                    "status_value": status, 
                    "result": res
                })
    
    # 기록만 수행
    elif c_type == "DEATH_CLAIM":
      append_raw_claim(claim, message = f"'{normalized_subject}'이(가) 죽었다는 기록이 추가됩니다.")
    
    # 기록만 수행
    elif c_type == "ITEM_STATUS_CLAIM":
      append_raw_claim(claim, message = f"'{normalized_subject}'의 상태가 '{claim.get('status_value')}'로 기록됩니다.")

    # TEMP: 관계 뉘앙스 검증 
    elif c_type == "RELATIONSHIP_CLAIM":
      query = claim.get('status_value') 
      res = calculate_relationship_nuance(normalized_subject, normalized_target, query)
      reports.append({
          "claim": c_type, 
          "subject": normalized_subject, 
          "target": normalized_target, 
          "status_value": query, 
          "result": res
      })

    # TEMP: 성격 묘사 검증
    elif c_type == "PERSONALITY_CLAIM":
      query = claim.get('status_value')
      res = calculate_personality_consistency(normalized_subject, query)
      reports.append({"claim": c_type, "result": res})

  return reports

  