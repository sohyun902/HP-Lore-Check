import json
from typing import Dict, List

import streamlit as st

import ChromaDB_utils
import graph_query_utils


try:
	from streamlit_agraph import Config, Edge, Node, agraph
except Exception:
	Config = None
	Edge = None
	Node = None
	agraph = None


NODE_COLORS = {
	"Character": "#1A73E8",
	"Item": "#FBBC05",
	"Organization": "#34A853",
	"Event": "#9C27B0"
}

DEATH_REL_TYPES = {"DIED_IN", "DIED_IN_EVENT"}
ITEM_STATUS_COLORS = {
	"damaged": "#F29900",
	"destroyed": "#9AA0A6",
}
ITEM_STATUS_PRIORITY = {
	"damaged": 1,
	"destroyed": 2,
}


def load_graph_status_counts():
	return graph_query_utils.get_graph_status_counts()


def load_timeline_events():
	return graph_query_utils.get_event_timeline()


def load_graph_snapshot(movie_index: int, event_index: int, node_labels: tuple):
	return graph_query_utils.get_graph_snapshot(movie_index, event_index, list(node_labels))


def load_archive_search(search_query: str, n_results: int = 3):
	return ChromaDB_utils.search_archive(search_query, n_results=n_results)


def _render_search_result_block(title: str, result_set: Dict, search_mode: str = "plot"):
	st.subheader(title)
	documents = result_set.get("documents", [[]])
	metadatas = result_set.get("metadatas", [[]])
	distances = result_set.get("distances", [[]])
	rerank_scores = result_set.get("rerank_scores", [[]])

	if not documents or not documents[0]:
		st.info("검색 결과가 없습니다.")
		return

	for index, document in enumerate(documents[0]):
		metadata = metadatas[0][index] if metadatas and metadatas[0] and index < len(metadatas[0]) else {}
		distance = distances[0][index] if distances and distances[0] and index < len(distances[0]) else None
		rerank_score = rerank_scores[0][index] if rerank_scores and rerank_scores[0] and index < len(rerank_scores[0]) else None
		score = max(0.0, (1.0 - float(distance)) * 100.0) if distance is not None else 0.0

		left, right = st.columns([1, 2])
		with left:
			st.metric("유사도", f"{score:.2f}%")
		with right:
			meta_parts = []

			if search_mode == "personality":
				char_name = metadata.get("name")
				if char_name:
					meta_parts.append(f"👤 대상 인물: {char_name}")
			else:
				for key in ["movie_index", "event_index"]:
					value = metadata.get(key)
					if value not in (None, ""):
						meta_parts.append(f"{key}: {value}")
			if meta_parts:
				st.caption(" | ".join(meta_parts))
			if rerank_score is not None:
				st.caption(f"Rerank score: {float(rerank_score):.3f}")
			st.write(document)


def _build_graph_from_snapshot(rows: List[Dict]):
	nodes = {}
	edges = {}
	item_status_overrides = {}

	for row in rows:
		event_id = row.get("event_id")
		if event_id and event_id not in nodes:
			# Prefer concise Movie N/Event M label for visibility; fall back to event_code
			movie_idx = row.get("movie_index")
			event_idx = row.get("event_index")
			if movie_idx is not None and event_idx is not None:
				try:
					visible_label = f"Movie {int(movie_idx)} / Event {int(event_idx)}"
				except (TypeError, ValueError):
					visible_label = row.get("event_code") or "Event"
			else:
				visible_label = row.get("event_code") or "Event"
			nodes[event_id] = {
				"id": event_id,
				"label": str(visible_label),
				"title": str(row.get("event_label") or visible_label),
				"size": 15,
				"color": NODE_COLORS.get("Event", "#9C27B0"),
			}

		node_id = row.get("node_id")
		if node_id and node_id not in nodes:
			node_labels = row.get("node_labels") or []
			rel_type = row.get("rel_type")
			if rel_type is None and "Item" in node_labels:
				continue
			primary_label = next((label for label in node_labels if label in NODE_COLORS), "Event")
			if rel_type in DEATH_REL_TYPES and "Character" in node_labels:
				color = "#D93025"
			else:
				color = NODE_COLORS.get(primary_label, "#A0AEC0")
			nodes[node_id] = {
				"id": node_id,
				"label": str(row.get("node_label") or primary_label),
				"title": primary_label,
				"size": 20 if primary_label != "Event" else 26,
				"color": color,
			}
		elif node_id and row.get("rel_type") in DEATH_REL_TYPES and "Character" in (row.get("node_labels") or []):
			nodes[node_id]["color"] = "#D93025"

		if "Item" in (row.get("node_labels") or []):
			rel_type = row.get("rel_type")
			rel_properties = row.get("rel_properties") or {}
			status_value = str(rel_properties.get("status") or "").strip().lower()
			if rel_type == "STATUS_CHANGED_IN_EVENT" and status_value in ITEM_STATUS_COLORS:
				current_status = item_status_overrides.get(node_id)
				current_priority = ITEM_STATUS_PRIORITY.get(current_status[0], 0) if current_status else 0
				new_priority = ITEM_STATUS_PRIORITY[status_value]
				if new_priority >= current_priority:
					item_status_overrides[node_id] = (status_value, ITEM_STATUS_COLORS[status_value])

		start_id = row.get("start_id")
		end_id = row.get("end_id")
		rel_type = row.get("rel_type")
		if start_id and end_id and rel_type:
			# Filter out noisy membership event-specific relation types
			if rel_type in ("JOINED_ORG_IN", "LEFT_ORG_IN", "DIED_IN", "DIED_IN_EVENT", "STATUS_CHANGED_IN_EVENT"):
				continue
			edge_key = f"{start_id}:{end_id}:{rel_type}"
			if edge_key not in edges:
				rel_props = row.get("rel_properties") or {}
				if rel_type == "PARTICIPATED_IN_EVENT":
					edge_label = ""
					edge_title = ""
				elif rel_type == "MEMBER_OF":
					joined = rel_props.get("joined_at")
					left = rel_props.get("left_at")
					parts = []
					if joined:
						parts.append(f"joined_at: {joined}")
					if left:
						parts.append(f"left_at: {left}")
					edge_label = rel_type
					edge_title = " | ".join(parts) if parts else rel_props.get("description") or rel_type
				elif rel_type == "INTERACTED_IN":
					edge_label = rel_type
					edge_title = rel_props.get("description") or rel_type
				else:
					edge_label = rel_type
					edge_title = rel_type
				edges[edge_key] = {
					"source": start_id,
					"target": end_id,
					"label": edge_label,
					"title": edge_title,
				}

	for node_id, (_, color) in item_status_overrides.items():
		if node_id in nodes:
			nodes[node_id]["color"] = color

	return list(nodes.values()), list(edges.values())


def render_agraph_graph(nodes: List[Dict], edges: List[Dict], height: int):
	if agraph is None or Node is None or Edge is None or Config is None:
		st.info("streamlit-agraph를 사용할 수 없어 그래프를 표시하지 못했습니다.")
		return

	agraph_nodes = [
		Node(
			id=node["id"],
			label=node.get("label", node["id"]),
			size=node.get("size", 20),
			color=node.get("color", "#97C2FC"),
		)
		for node in nodes
	]
	agraph_edges = [
		Edge(
			source=edge["source"],
			target=edge["target"],
			label=edge.get("label", ""),
			title=edge.get("title", ""),
			type="CURVE_SMOOTH",
		)
		for edge in edges
	]
	config = Config(
		width="100%",
		height=height,
		directed=True,
		physics=True,
		nodeHighlightBehavior=True,
		collapsible=False,
	)

	agraph(agraph_nodes, agraph_edges, config)


def render_pyvis_graph(nodes: List[Dict], edges: List[Dict], height: int):
	try:
		import base64
		from pyvis.network import Network
	except Exception:
		raise

	net = Network(height=f"{height}px", width="100%", directed=True)
	net.toggle_physics(True)

	for node in nodes:
		net.add_node(
			node["id"],
			label=node.get("label", node["id"]),
			title=node.get("title", ""),
			color=node.get("color", "#97C2FC"),
			size=node.get("size", 20),
		)

	for edge in edges:
		# pyvis supports label via 'title' or 'label' depending on version; set both
		net.add_edge(edge["source"], edge["target"], label=edge.get("label", ""), title=edge.get("title", ""))

	html = net.generate_html()
	encoded_html = base64.b64encode(html.encode("utf-8")).decode("ascii")
	st.iframe(src=f"data:text/html;base64,{encoded_html}", height=height)


def render_sidebar():
	st.sidebar.title("🔮 HP Lore-Check")
	st.sidebar.subheader("📊 Knowledge DB Status")

	counts = load_graph_status_counts()
	st.sidebar.text(f"• Characters: {counts.get('Character', 0)}개")
	st.sidebar.text(f"• Items: {counts.get('Item', 0)}개")
	st.sidebar.text(f"• Organizations: {counts.get('Organization', 0)}개")
	st.sidebar.text(f"• Events: {counts.get('Event', 0)}개")

	st.sidebar.divider()
	st.sidebar.markdown("## 🔍 아카이브 검색")
	search_query = st.sidebar.text_input(
		"검색",
		placeholder="예: The event when Snape protected Lily.",
		key="archive_search_query",
	)

	search_type = st.sidebar.radio(
		"검색 대상",
		["시나리오", "인물 성격"],
		index=0,
		horizontal=True,
		key="archive_search_type"
	)

	mode_map = {"시나리오": "plot", "인물 성격": "personality"}
	selected_mode = mode_map[search_type]


	if search_query.strip():
		search_results = load_archive_search(search_query.strip(), n_results=3)
		
		if selected_mode == "plot":
			_render_search_result_block("Plot Archive", search_results.get("plot", {}), search_mode = "plot")
		elif selected_mode == "personality":
			_render_search_result_block("Personality Archive", search_results.get("personality", {}), search_mode = "personality")

	st.sidebar.divider()
	st.sidebar.subheader("⚙️ 그래프 노드 필터")
	st.sidebar.checkbox("Character (인물)", value=True, key="sidebar_filter_character")
	st.sidebar.checkbox("Item (아이템)", value=True, key="sidebar_filter_item")
	st.sidebar.checkbox("Organization (조직)", value=True, key="sidebar_filter_organization")


def render_tab_two():
	st.markdown("### [⏳ 타임라인 제어 슬라이더]")
	timeline_events = load_timeline_events()

	if not timeline_events:
		st.warning("Event 데이터가 없어 그래프를 표시할 수 없습니다.")
		return

	movie_to_events = {}
	for event in timeline_events:
		try:
			movie_index = int(event.get("movie_index") or 0)
			event_index = int(event.get("event_index") or 0)
		except (TypeError, ValueError):
			continue
		if movie_index <= 0 or event_index <= 0:
			continue
		movie_to_events.setdefault(movie_index, set()).add(event_index)

	if not movie_to_events:
		st.warning("유효한 movie/event 인덱스를 찾지 못했습니다.")
		return

	movies = sorted(movie_to_events.keys())
	for movie_index in movies:
		movie_to_events[movie_index] = sorted(movie_to_events[movie_index])

	selected_movie = st.slider(
		"Movie Series 선택",
		min_value=movies[0],
		max_value=movies[-1],
		value=movies[-1],
		step=1,
		format="Movie %d",
	)

	available_event_indices = movie_to_events.get(selected_movie, [])
	if not available_event_indices:
		st.warning("선택한 Movie에 Event 데이터가 없습니다.")
		return

	movie_state_key = "tab2_selected_movie"
	event_state_key = "tab2_selected_event_index"

	if st.session_state.get(movie_state_key) != selected_movie:
		st.session_state[movie_state_key] = selected_movie
		st.session_state[event_state_key] = available_event_indices[0]

	current_event_index = st.session_state.get(event_state_key, available_event_indices[0])
	if current_event_index not in available_event_indices:
		current_event_index = available_event_indices[0]
		st.session_state[event_state_key] = current_event_index

	st.markdown(
		(
			"Event Index 선택 "
			f"<span style='color:#9CA3AF;'> | 범위: {available_event_indices[0]}-{available_event_indices[-1]}</span>"
		),
		unsafe_allow_html=True,
	)

	selected_event_index = st.number_input(
		"Event Index 선택",
		min_value=available_event_indices[0],
		max_value=available_event_indices[-1],
		value=int(current_event_index),
		step=1,
		key=f"tab2_event_index_input_movie_{selected_movie}",
		label_visibility="collapsed",
	)

	if selected_event_index in available_event_indices:
		st.session_state[event_state_key] = int(selected_event_index)
	else:
		closest_event_index = min(available_event_indices, key=lambda event_idx: abs(event_idx - int(selected_event_index)))
		st.session_state[event_state_key] = closest_event_index
		st.info(f"해당 Movie에 Event {int(selected_event_index)}가 없어 가장 가까운 Event {closest_event_index}로 표시합니다.")

	current_event_index = st.session_state[event_state_key]
	st.markdown(f"#### 🌐지식 그래프 렌더링 상태: Movie {selected_movie}- Event {current_event_index}")

	current_event = next(
		(
			event
			for event in timeline_events
			if int(event.get("movie_index") or 0) == selected_movie
			and int(event.get("event_index") or 0) == current_event_index
		),
		None,
	)

	if current_event is None:
		st.warning("선택한 Movie/Event 조합의 상세 이벤트를 찾지 못했습니다.")
		return

	selected_labels = []
	if st.session_state.get("sidebar_filter_character", True):
		selected_labels.append("Character")
	if st.session_state.get("sidebar_filter_item", True):
		selected_labels.append("Item")
	if st.session_state.get("sidebar_filter_organization", True):
		selected_labels.append("Organization")

	if not selected_labels:
		st.warning("사이드바에서 최소 하나의 노드 필터를 선택하세요.")
		return

	with st.spinner("그래프를 불러오는 중입니다..."):
		snapshot_rows = load_graph_snapshot(
			selected_movie,
			current_event_index,
			tuple(selected_labels),
		)
		nodes, edges = _build_graph_from_snapshot(snapshot_rows)

		if nodes and edges:
			try:
				render_pyvis_graph(nodes, edges, height=550)
			except Exception:
				render_agraph_graph(nodes, edges, height=550)
		else:
			st.info("그래프를 표시할 데이터가 없습니다.")
