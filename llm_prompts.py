# llm_prompts.py

# LLM 프롬프트 생성 함수
def generate_llm_prompt(user_input_sentence, character_list_json, organization_list_json, item_list_json, family_relationship_list_json):
  return f'''You are an Information Extraction (IE) module for a Harry Potter Lore-Check pipeline.
Your ONLY job is to read the sentence and extract data for a 2-Phase verification system in strict JSON format.

[Known Official Entities]
- Characters: {character_list_json}
- Organizations: {organization_list_json}
- Items: {item_list_json}

[Family Relationship Reference List]
{family_relationship_list_json}

[Task 1: Mentioned Entities]
List ALL characters, items, and organizations mentioned in the text.
- Normalize names using the [Known Official Entities] list.
- Set "is_canon": true if matched, false otherwise.
- Set "mention_context":
    - "ACTIVE" if the entity is directly participating in the sentence's main event, action, or state. (e.g., "Harry attacked Draco.”, “Voldemort was holding the Elder Wand.”)
    - "PAST_DEATH_MENTION" if the sentence refers to a character's death as a past event, often within a recollection, report, or discussion, rather than asserting it directly. (e.g., "Harry recalled the moment that Voldemort died.")
    - "PAST_DESTRUCTION_MENTION" if the sentence refers to an item's destruction as a past event, often within a recollection, report, or discussion, rather than asserting it directly. (e.g., "Harry told that he destroyed the Elder Wand.")
    - "MENTIONED_ONLY" if the entity is referenced, discussed, remembered, or indirectly mentioned, but is NOT actively participating in the sentence’s main event. (e.g., "Lucius says he hates Voldemort.")

[Task 2: Claim Extraction (For Phase 2 - Lore Logic Check)]
Extract specific lore claims into exactly one of these 4 types:
1. "OWNERSHIP_CLAIM": A character owns, holds, uses, or acquires an item. (subject: Character, target: Item)
2. "ITEM_STATUS_CLAIM": An item's physical state changes.
   - status_value MUST be one of: [Repaired, Damaged, Destroyed, or null].
3. "FAMILY_CLAIM": Two characters are described as family members.
   - status_value MUST be from [Family Relationship Reference List].
4. "AFFILIATION_CLAIM": A character is a member of, or loyal to an organization/house.
   - status_value MUST be from [Active, Former, Left, Newly_Join]
5. "DEATH_CLAIM" : The sentence explicitly asserts that a character dies or is killed. (subject: Character, target: killer Character or null)
	 - status_value MUST be from [Dead]
6. "RELATIONSHIP_CLAIM": The interaction, tone, or relationship nuance between two characters.
   - status_value MUST BE EXACTLY "RAW_INPUT". Do not write anything else.
7. "PERSONALITY_CLAIM": A character's personality trait, alignment, or moral status.
   - status_value MUST BE EXACTLY "RAW_INPUT". Do not write anything else.
   
* CRITICAL RULE 1: Ensure that names in Task 2 are IDENTICAL to the normalized names in Task 1.
* CRITICAL RULE 2: If a claim is already captured by 'mention_context' (e.g., an explicit death or destruction claim), do NOT create a separate ITEM_STATUS_CLAIM for it. Focus on other claims.
* CRITICAL RULE 3: For RELATIONSHIP_CLAIM and PERSONALITY_CLAIM, you MUST set status_value to "RAW_INPUT". Do not attempt to summarize or extract the text yourself.

[Output JSON Schema]
{{
  "mentioned_entities": [
    {{ "name": "<Entity Name>", "type": "CHARACTER|ITEM|ORGANIZATION", "is_canon": true/false, "mention_context": "ACTIVE|PAST_DEATH_MENTION|PAST_DESTRUCTION_MENTION|MENTIONED_ONLY" }}
  ],
"claims": [
    {{
      "claim_type": "<Type>",
      "subject": "<Entity Name>",
      "target": "<Entity Name or null>",
      "status_value": "<Value, 'RAW_INPUT' or null>"
    }}
  ]
}}

[Examples]
Input: "Voldemort was destroying the Elder Wand."
Output:
{{
  "mentioned_entities": [
    {{ "name": "Tom Marvolo Riddle", "type": "CHARACTER", "is_canon": true, "mention_context": "ACTIVE" }},
    {{ "name": "Elder Wand", "type": "ITEM", "is_canon": true, "mention_context": "ACTIVE" }}
  ],
  "claims": [
    {{
      "claim_type": "ITEM_STATUS_CLAIM",
      "subject": "Elder Wand",
      "target": null,
      "status_value": "Destroyed"
    }}
  ]
}}

Input: "Sirius Black was killed by Bellatrix Lestrange."
Output:
{{
  "mentioned_entities": [
    {{ "name": "Sirius Black III", "type": "CHARACTER", "is_canon": true, "mention_context": "ACTIVE" }},
    {{ "name": "Bellatrix Lestrange (née Black)", "type": "CHARACTER", "is_canon": true, "mention_context": "ACTIVE" }}
  ],
  "claims": [
    {{
      "claim_type": "DEATH_CLAIM",
      "subject": "Sirius Black III",
      "target": "Bellatrix Lestrange",
      "status_value": "Dead"
    }}
  ]
}}

Input: {user_input_sentence}
Output:'''