import json
import html
import os
import re
import time
from typing import Dict, List, Optional

from dotenv import load_dotenv

# Reduce noisy logs from transformers / huggingface while the app runs.
# Set env vars and lower HF/transformers verbosity before heavy imports.
import logging
import os
try:
    # Disable HF telemetry and reduce transformers verbosity
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    from transformers import logging as hf_logging

    hf_logging.set_verbosity_error()
    try:
        hf_logging.disable_progress_bar()
    except Exception:
        pass
    logging.getLogger("transformers").setLevel(logging.ERROR)
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
except Exception:
    # If transformers isn't installed yet, continue — suppression is best-effort.
    pass

from google import genai
import google.genai.errors as genai_errors

import streamlit as st

import graph_view
import neo4j_utils
from scenario_segmentation import segment_for_llm_input
from llm_prompts import generate_llm_prompt
from lore_validators import validation_on_claims, validation_on_entities


load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
REQUEST_SLEEP_SECONDS = float(os.getenv("LORE_CHECK_REQUEST_SLEEP_SECONDS", "5"))

if GOOGLE_API_KEY:
    gemini_client_model = genai.Client(api_key=GOOGLE_API_KEY)
else:
    gemini_client_model = None


def _get_reference_json_payloads():
    if not any(
        [
            neo4j_utils.character_list,
            neo4j_utils.organization_list,
            neo4j_utils.item_list,
            neo4j_utils.distinct_family_descriptions,
        ]
    ):
        try:
            neo4j_utils.refresh_cached_metadata()
        except Exception:
            pass

    return (
        json.dumps(neo4j_utils.character_list, ensure_ascii=False),
        json.dumps(neo4j_utils.organization_list, ensure_ascii=False),
        json.dumps(neo4j_utils.item_list, ensure_ascii=False),
        json.dumps(neo4j_utils.distinct_family_descriptions, ensure_ascii=False),
    )


def _is_streamlit_runtime() -> bool:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        return get_script_run_ctx() is not None
    except Exception:
        return False


def split_text_into_sentences(text: str) -> List[str]:
    normalized = re.sub(r"\s+", " ", text.strip())
    if not normalized:
        return []
    fragments = re.split(r"(?<=[.!?])\s+(?=[\"'“”A-Z가-힣])", normalized)
    return [fragment.strip() for fragment in fragments if fragment.strip()]


def run_lore_check_pipeline(sentence: str, llm_model: str = "gemini", display_text: Optional[str] = None):
    character_list_json, organization_list_json, item_list_json, family_relationship_list_json = _get_reference_json_payloads()
    display_sentence = display_text or sentence

    current_prompt = generate_llm_prompt(
        sentence,
        character_list_json,
        organization_list_json,
        item_list_json,
        family_relationship_list_json,
    )

    if llm_model != "gemini" or not gemini_client_model:
        return None

    max_retries = 3
    backoff_seconds = REQUEST_SLEEP_SECONDS
    llm_response_text = ""

    for attempt in range(max_retries + 1):
        try:
            response = gemini_client_model.models.generate_content(
                model="gemini-3.1-flash-lite",
                contents=current_prompt,
            )
            llm_response_text = response.text or ""
            if llm_response_text:
                break
        except Exception:
            pass

        if attempt < max_retries:
            time.sleep(backoff_seconds)
            backoff_seconds *= 2

    if not llm_response_text:
        return None
    print(llm_response_text)
    json_string = llm_response_text.strip()
    if json_string.startswith("```json") and json_string.endswith("```"):
        json_string = json_string[7:-3].strip()

    try:
        extracted_data = json.loads(json_string)
        entities = extracted_data.get("mentioned_entities", [])
        claims = extracted_data.get("claims", [])

        entity_validation_reports = validation_on_entities(entities)
        claim_validation_reports = validation_on_claims(claims_json=claims, original_sentence=display_sentence)

        return {
            "sentence": display_sentence,
            "source_sentence": sentence,
            "entities_reports": entity_validation_reports,
            "claims_reports": claim_validation_reports,
        }
    except (json.JSONDecodeError, KeyError):
        return None


def _normalize_report_status(report: dict) -> str:
    result = report.get("result", {})
    return str(result.get("status", "UNKNOWN")).upper()


def _render_report_entry(report: dict, report_kind: str):
    status = _normalize_report_status(report)
    is_conflict = status == "CONFLICT"

    if report_kind == "entity":
        title = f"{report.get('entity', '-') }"
        subtitle = f"{report.get('entity_type', '-') } · {report.get('mention_context', '-') }"
    else:
        title = f"{report.get('claim', '-') }"
        subtitle = f"{report.get('subject', '-') } → {report.get('target', '-') }"

    border_color = "#dc2626" if is_conflict else "#d1d5db"
    background_color = "#fef2f2" if is_conflict else "#ffffff"
    badge_color = "#dc2626" if is_conflict else "#16a34a"
    badge_label = status

    message = report.get("result", {}).get("message")
    extra_fields = {
        key: value
        for key, value in report.items()
        if key not in {"result", "entity", "entity_type", "mention_context", "claim", "subject", "target", "status_value"}
        and value not in (None, "")
    }

    st.markdown(
        f"""
        <div style="border:1px solid {border_color}; border-left:5px solid {badge_color}; border-radius:10px; padding:0.85rem 1rem; margin-bottom:0.75rem; background:{background_color};">
          <div style="display:flex; justify-content:space-between; gap:0.75rem; align-items:flex-start;">
            <div>
              <div style="font-weight:700; color:#111827; font-size:1rem;">{title}</div>
              <div style="color:#6b7280; font-size:0.9rem; margin-top:0.15rem;">{subtitle}</div>
            </div>
            <div style="font-size:0.8rem; font-weight:700; color:white; background:{badge_color}; padding:0.25rem 0.55rem; border-radius:999px;">{badge_label}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if is_conflict and message:
        st.error(message)

    if is_conflict and extra_fields:
        with st.expander("추가 정보", expanded=False):
            st.json(extra_fields, expanded=False)


def _render_scenario_highlights(segments: List[dict], results: List[dict]):
    if not segments or not results:
        return

    rendered_sentences = []

    for index, segment in enumerate(segments):
        sentence = segment.get("text", "")
        result = results[index] if index < len(results) else {}
        sentence_reports = result.get("entities_reports", []) + result.get("claims_reports", [])
        conflict_reports = [report for report in sentence_reports if _normalize_report_status(report) == "CONFLICT"]
        warning_reports = [report for report in sentence_reports if _normalize_report_status(report) == "WARNING"]

        if conflict_reports:
            severity_background = "#fecaca"
            severity_message_color = "#991b1b"
            severity_detail_background = "#fff1f2"
            severity_label = "CONFLICT"
            severity_default_message = "충돌 사유가 없습니다."
        elif warning_reports:
            severity_background = "#fed7aa"
            severity_message_color = "#9a3412"
            severity_detail_background = "#fff7ed"
            severity_label = "WARNING"
            severity_default_message = "경고 사유가 없습니다."
        else:
            rendered_sentences.append(
                f'<span style="background:#bbf7d0; padding:0.05rem 0.25rem; border-radius:0.15rem;">{html.escape(sentence)}</span>'
            )
            continue

        selected_reports = conflict_reports if conflict_reports else warning_reports
        detail_lines = []
        for report in conflict_reports:
            message = report.get("result", {}).get("message")
            if message:
                detail_lines.append(
                    f'<div style="margin-top:0.35rem; color:#991b1b; font-weight:bold;">[CONFLICT] - {html.escape(message)}</div>'
                )
        for report in warning_reports:
            message = report.get("result", {}).get("message")
            if message:
                detail_lines.append(
                    f'<div style="margin-top:0.35rem; color:#9a3412;">[WARNING] - {html.escape(message)}</div>'
                )
            
            evidence = report.get("result", {}).get("evidence")
            if evidence not in (None, ""):
                detail_lines.append(
                    f'<div style="margin-top:0.35rem; color:#111827;"><div style="font-weight:700; margin-bottom:0.2rem;">evidence</div><pre style="white-space:pre-wrap; word-break:break-word; margin:0; padding:0.55rem; background:#ffffff; border-radius:0.25rem;">{html.escape(str(evidence))}</pre></div>'
                )

        message_html = "".join(detail_lines) or f'<div style="margin-top:0.35rem; color:{severity_message_color};">{html.escape(severity_default_message)}</div>'

        context_text = segment.get("context_text", "")
        if context_text:
            summary_content = f'<div style="font-size:0.82rem; color:#6b7280; margin-bottom:0.2rem;">{html.escape(context_text)}</div><div>{html.escape(sentence)}</div>'
        else:
            summary_content = html.escape(sentence)

        rendered_sentences.append(
            f'<details style="display:inline-block; margin:0 0.15rem 0.2rem 0; vertical-align:baseline;"><summary style="list-style:none; cursor:pointer; background:{severity_background}; padding:0.05rem 0.25rem; border-radius:0.15rem; display:inline;">{summary_content}</summary><div style="margin-top:0.35rem; padding:0.4rem 0.55rem; background:{severity_detail_background}; border-radius:0.25rem; line-height:1.6;">{message_html}</div></details>'
        )

    st.markdown(
        f'<div style="line-height:2.0; white-space:normal; font-size:1rem; color:#111827;">{" ".join(rendered_sentences)}</div>',
        unsafe_allow_html=True,
    )


def render_sidebar():
    graph_view.render_sidebar()


def _reset_to_initial_screen_state():
    keys_to_clear = [
        "scenario_text_input",
        "scenario_text_file",
        "lore_check_results",
        "archive_search_query",
        "sidebar_filter_character",
        "sidebar_filter_item",
        "sidebar_filter_organization",
        "tab2_selected_movie",
        "tab2_selected_event_index",
    ]
    for key in keys_to_clear:
        st.session_state.pop(key, None)


def _render_global_reset_button():
    st.sidebar.divider()
    if st.sidebar.button("🧹 새로고침", use_container_width=True, key="reset_all_ui_state"):
        _reset_to_initial_screen_state()
        st.rerun()


def render_tab_one():

    try:
        neo4j_utils.refresh_cached_metadata()
    except Exception:
        pass

    st.markdown("### 📚 시나리오 텍스트 입력")

    if "scenario_buffer" not in st.session_state:
        st.session_state["scenario_buffer"] = ""

    left, right = st.columns([2, 1])

    with left:
        scenario_text = st.text_area(
            "검증할 본문을 입력하세요",
            height=260,
            placeholder='"Harry Potter gave the elder wand to his son James Potter II..."',
            value = st.session_state["scenario_buffer"],
            key="scenario_text_input",
        )
    with right:
        uploaded_file = st.file_uploader("TXT 파일 업로드", type=["txt"], key="scenario_text_file")
        if uploaded_file is not None:
            uploaded_text = uploaded_file.read().decode("utf-8", errors="ignore")
            st.session_state["scenario_buffer"] = uploaded_text
            st.success("파일 내용을 불러왔습니다.")
            st.caption(f"문장 수: {len(split_text_into_sentences(uploaded_text))}")

    run_clicked = st.button("🚀 Lore Check 실행", use_container_width=True)
    
    final_text_to_process = scenario_text.strip()
    if not final_text_to_process and st.session_state.get("scenario_buffer"):
        final_text_to_process = st.session_state["scenario_buffer"].strip()
    
    segments = segment_for_llm_input(final_text_to_process) if final_text_to_process else []

    if final_text_to_process:
        st.caption(f"입력 길이: {len(final_text_to_process):,}자")

        if run_clicked:
            if not segments:
                st.warning("입력 시나리오를 분리할 수 없습니다.")
                return

            results = []
            with st.spinner("충돌 검증 중..."):
                for index, segment in enumerate(segments):
                    if index > 0:
                        time.sleep(REQUEST_SLEEP_SECONDS)
                    result = run_lore_check_pipeline(
                        segment.get("llm_input_text", segment.get("text", "")),
                        llm_model="gemini",
                        display_text=segment.get("text", ""),
                    )
                    if result:
                        result["segment_id"] = segment.get("segment_id")
                        result["segment_context_text"] = segment.get("context_text", "")
                        result["segment_reason"] = segment.get("reason", "")
                        results.append(result)

            if not results:
                st.error("검증 결과를 가져오지 못했습니다. LLM 응답 또는 API 설정을 확인하세요.")
                return

            st.session_state["lore_check_results"] = results

    if st.session_state.get("lore_check_results"):
        st.markdown("### 검증 결과")
        if final_text_to_process:
            _render_scenario_highlights(segments, st.session_state["lore_check_results"])
    elif not final_text_to_process:
        st.info("문장을 입력한 뒤 실행하면 설정 오류 여부를 확인할 수 있습니다.")

    if st.session_state.get("lore_check_results"):
        st.divider()
        confirm_apply_clicked = st.button(
            "✅ 위 시나리오 최종 DB 반영 (Confirm)",
            use_container_width=True,
            key="confirm_db_apply_button",
        )
        if confirm_apply_clicked:
            target_movie = 999
            target_event = 999
            all_claims_reports = []

            active_characters = set()
            mentioned_characters = set()
            active_organizations = set()
            active_items = set()

            for res in st.session_state["lore_check_results"]:
                entities_reports = res.get("entities_reports", [])
                claims_reports = res.get("claims_reports", [])
                
                for ent in entities_reports:
                    e_name = ent.get("entity")
                    e_type = ent.get("entity_type")
                    m_ctx = ent.get("mention_context")
                    status = ent.get("result", {}).get("status")
                        
                    if e_name:
                        if m_ctx == "ACTIVE" or status == "INFO":
                            if e_type == "CHARACTER":
                                active_characters.add(e_name)
                            elif e_type == "ORGANIZATION":
                                active_organizations.add(e_name)
                            elif e_type == "ITEM":
                                active_items.add(e_name) 
                        elif e_type == "CHARACTER" and m_ctx in ["MENTIONED_ONLY", "PAST_DEATH_MENTION"]:
                            mentioned_characters.add(e_name)

                for claim in claims_reports:
                    c_type = claim.get("claim")
                    subject = claim.get("subject")
                
                    if c_type in ["DEATH_CLAIM", "ITEM_STATUS_CLAIM"]:
                        if subject in active_characters or subject in active_items:
                            all_claims_reports.append(claim)
                    elif c_type == "OWNERSHIP_CLAIM":
                        if subject in active_characters:
                            all_claims_reports.append(claim)
                    else:
                        all_claims_reports.append(claim)

            with st.spinner("DB 업데이트 중..."):
                from db_update import execute_db_timeline_update
                update_summary = execute_db_timeline_update(
                    claims_reports=all_claims_reports,
                    active_characters=list(active_characters),
                    mentioned_characters=list(mentioned_characters),
                    active_organizations=list(active_organizations),
                    active_items=list(active_items),
                    movie_index=target_movie,
                    event_index=target_event,
                    original_scenario_text = final_text_to_process,
                )

            st.success(f"🧪 [후속작 테스트 완료] 'TestAnchor(M999-E999)' 노드에 연결되었습니다!")
            st.caption(f"ℹ️ 정식 반영 시 원작 완결 이후 시점인 **Movie {target_movie} - Event {target_event}**로 등록됩니다.")
            st.write(
                f"• 사망 : {update_summary['DEATH_CLAIM']}건 | "
                f"• 아이템 상태 : {update_summary['ITEM_STATUS_CLAIM']}건 | "
                f"• 소속 : {update_summary['AFFILIATION_CLAIM']}건"
                f"• 소유권: {update_summary['OWNERSHIP_CLAIM']}건",
                f"• 관계: {update_summary['RELATIONSHIP_CLAIM']}건 | "
            )

            try:
                neo4j_utils.refresh_cached_metadata()
            except Exception:
                pass

def render_tab_two():
    graph_view.render_tab_two()


def render_dashboard():
    st.set_page_config(
        page_title="Harry Potter Lore-Check Dashboard",
        page_icon="🔮",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    st.markdown(
        """
        <style>
        .main-title {
            font-size: 2.25rem;
            font-weight: 800;
            letter-spacing: -0.03em;
            color: #111827;
            margin-bottom: 0.25rem;
        }
        .sub-title {
            color: #4b5563;
            margin-bottom: 1rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="main-title">🔮 Harry Potter Lore-Check & Building Dashboard</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">시나리오 검증, 지식 그래프 타임라인 추적, 시나리오 아카이브 검색을 한 화면에서 다루는 작업 공간입니다.</div>',
        unsafe_allow_html=True,
    )

    render_sidebar()
    _render_global_reset_button()

    tab_one, tab_two = st.tabs(["📖 시나리오 검증 및 업로드", "📊 지식 그래프 타임라인 뷰어"])
    with tab_one:
        render_tab_one()
    with tab_two:
        render_tab_two()


def run_cli_demo():
    test_sentences = [
        "During his first week at Hogwarts, Harry realizes that Professor Snape's peculiar looks from the head table indicate a secret, protective guardianship over his life."
    ]
    all_results = []
    try:
        for sentence in test_sentences:
            segments = segment_for_llm_input(sentence)
            for segment in segments:
                result = run_lore_check_pipeline(
                    segment.get("llm_input_text", segment.get("text", "")),
                    llm_model="gemini",
                    display_text=segment.get("text", ""),
                )
                if result:
                    all_results.append(result)
    finally:
        neo4j_utils.driver.close()
        print("\nNeo4j driver closed.")

    for res in all_results:
        print(json.dumps(res, indent=2, ensure_ascii=False))


def main():
    if _is_streamlit_runtime():
        render_dashboard()
    else:
        run_cli_demo()


if __name__ == "__main__":
    main()