from neo4j_utils import driver


def get_event_timeline():
  query = """
    MATCH (e:Event)
    RETURN e.movie_index AS movie_index,
         e.event_index AS event_index,
         e.event_id AS event_id,
         coalesce(e.summary, e.description, e.title, e.name, e.event_id) AS label
    ORDER BY e.movie_index ASC, e.event_index ASC
  """

  with driver.session() as session:
    result = session.run(query)
    return [dict(record) for record in result]


def _parse_event_code(event_code):
  if not event_code:
    return None

  try:
    movie_part, event_part = str(event_code).split('-E')
    movie_index = int(movie_part.replace('M', ''))
    event_index = int(event_part)
    return movie_index, event_index
  except (ValueError, AttributeError):
    return None


def _is_event_within_membership(current_event_code, joined_at, left_at):
  current_value = _parse_event_code(current_event_code)
  joined_value = _parse_event_code(joined_at)
  left_value = _parse_event_code(left_at)

  if current_value is None or joined_value is None:
    return False

  if current_value < joined_value:
    return False

  if left_value is not None and current_value >= left_value:
    return False

  return True


def get_graph_snapshot(movie_index, event_index, node_labels=None):
  allowed_labels = list(node_labels or [])

  direct_query = """
    MATCH (e:Event {movie_index: $movie_index, event_index: $event_index})
    OPTIONAL MATCH (e)<-[r]-(n)
    WHERE type(r) <> 'NEXT_EVENT'
      AND n IS NOT NULL
      AND NOT 'Event' IN labels(n)
      AND (size($allowed_labels) = 0 OR any(label IN labels(n) WHERE label IN $allowed_labels))
    RETURN DISTINCT
      e.movie_index AS movie_index,
      e.event_index AS event_index,
      elementId(e) AS event_id,
      e.event_id AS event_code,
      coalesce(e.summary, e.description, e.title, e.name, e.event_id) AS event_label,
      elementId(n) AS node_id,
      labels(n) AS node_labels,
      coalesce(n.name, n.event_id, n.title, n.summary, elementId(n)) AS node_label,
      properties(n) AS node_properties,
      elementId(startNode(r)) AS start_id,
      elementId(endNode(r)) AS end_id,
      CASE
        WHEN type(r) IN ['HELD_IN_EVENT', 'TARGET_OF_INTERACTION_IN', 'INTERACTED_IN', 'OWNED_AT_EVENT'] THEN NULL
        ELSE type(r)
      END AS rel_type,
      properties(r) AS rel_properties
    ORDER BY movie_index ASC, event_index ASC
  """

  interaction_query = """
    MATCH (e:Event {movie_index: $movie_index, event_index: $event_index})
    MATCH (s:Character)-[r:INTERACTED_IN]->(e)
    MATCH (t:Character {name: r.with_whom})
    WHERE (size($allowed_labels) = 0 OR any(label IN labels(t) WHERE label IN $allowed_labels))
    RETURN DISTINCT
      e.movie_index AS movie_index,
      e.event_index AS event_index,
      elementId(e) AS event_id,
      e.event_id AS event_code,
      coalesce(e.summary, e.description, e.title, e.name, e.event_id) AS event_label,
      elementId(t) AS node_id,
      labels(t) AS node_labels,
      coalesce(t.name, t.event_id, t.title, t.summary, elementId(t)) AS node_label,
      properties(t) AS node_properties,
      elementId(s) AS start_id,
      elementId(t) AS end_id,
      'INTERACTED_IN' AS rel_type,
      properties(r) AS rel_properties
    ORDER BY movie_index ASC, event_index ASC
  """

  item_query = """
    MATCH (e:Event {movie_index: $movie_index, event_index: $event_index})
    MATCH (c:Character)-[m:OWNED_AT_EVENT]->(e)
    OPTIONAL MATCH (i:Item)
    WHERE coalesce(i.original_extracted, i.name, '') = coalesce(m.item_name, '')
      AND (size($allowed_labels) = 0 OR any(label IN labels(i) WHERE label IN $allowed_labels))
    RETURN DISTINCT
      e.movie_index AS movie_index,
      e.event_index AS event_index,
      elementId(e) AS event_id,
      e.event_id AS event_code,
      coalesce(e.summary, e.description, e.title, e.name, e.event_id) AS event_label,
      elementId(i) AS node_id,
      labels(i) AS node_labels,
      coalesce(i.original_extracted, i.name, i.title, i.event_id, elementId(i)) AS node_label,
      properties(i) AS node_properties,
      elementId(c) AS start_id,
      elementId(i) AS end_id,
      'OWNED_AT_EVENT' AS rel_type,
      properties(m) AS rel_properties
    ORDER BY movie_index ASC, event_index ASC
  """

  item_fallback_query = """
    MATCH (e:Event {movie_index: $movie_index, event_index: $event_index})
    MATCH (i:Item)-[s:STATUS_CHANGED_IN_EVENT]->(e)
    WHERE toLower(coalesce(s.status, '')) IN ['damaged', 'destroyed']
      AND (size($allowed_labels) = 0 OR any(label IN labels(i) WHERE label IN $allowed_labels))
    
    CALL (i, e) {
      MATCH (c:Character)-[m:OWNED_AT_EVENT]->(oe:Event)
      WHERE toLower(coalesce(m.item_name, '')) IN [
        toLower(coalesce(i.name, '')),
        toLower(coalesce(i.original_extracted, ''))
      ]
        AND (
          oe.movie_index < e.movie_index
          OR (oe.movie_index = e.movie_index AND oe.event_index <= e.event_index)
        )
      RETURN c, m, oe
      ORDER BY oe.movie_index DESC, oe.event_index DESC
      LIMIT 1
    }
    WITH e, i, c, m
    WHERE c IS NOT NULL
    RETURN DISTINCT
      e.movie_index AS movie_index,
      e.event_index AS event_index,
      elementId(e) AS event_id,
      e.event_id AS event_code,
      coalesce(e.summary, e.description, e.title, e.name, e.event_id) AS event_label,
      elementId(i) AS node_id,
      labels(i) AS node_labels,
      coalesce(i.original_extracted, i.name, i.title, i.event_id, elementId(i)) AS node_label,
      properties(i) AS node_properties,
      elementId(c) AS start_id,
      elementId(i) AS end_id,
      'OWNED_AT_EVENT' AS rel_type,
      properties(m) AS rel_properties
    ORDER BY movie_index ASC, event_index ASC
  """

  org_query = """
    MATCH (e:Event {movie_index: $movie_index, event_index: $event_index})
    MATCH (c:Character)-[:PARTICIPATED_IN_EVENT]->(e)
    OPTIONAL MATCH (c)-[m:MEMBER_OF]->(o:Organization)
    WHERE o IS NOT NULL
      AND (size($allowed_labels) = 0 OR any(label IN labels(o) WHERE label IN $allowed_labels))
    RETURN DISTINCT
      e.movie_index AS movie_index,
      e.event_index AS event_index,
      elementId(e) AS event_id,
      e.event_id AS event_code,
      coalesce(e.summary, e.description, e.title, e.name, e.event_id) AS event_label,
      m.joined_at AS joined_at,
      m.left_at AS left_at,
      elementId(o) AS node_id,
      labels(o) AS node_labels,
      coalesce(o.name, o.title, o.event_id, elementId(o)) AS node_label,
      properties(o) AS node_properties,
      elementId(c) AS start_id,
      elementId(o) AS end_id,
      CASE
        WHEN type(m) = 'MEMBER_OF' THEN 'MEMBER_OF'
        ELSE type(m)
      END AS rel_type,
      properties(m) AS rel_properties
    ORDER BY movie_index ASC, event_index ASC
  """

  with driver.session() as session:
    direct_results = [dict(record) for record in session.run(direct_query, movie_index=movie_index, event_index=event_index, allowed_labels=allowed_labels)]
    interaction_results = [dict(record) for record in session.run(interaction_query, movie_index=movie_index, event_index=event_index, allowed_labels=allowed_labels)]
    item_results = [dict(record) for record in session.run(item_query, movie_index=movie_index, event_index=event_index, allowed_labels=allowed_labels)]
    fallback_item_results = [dict(record) for record in session.run(item_fallback_query, movie_index=movie_index, event_index=event_index, allowed_labels=allowed_labels)]
    org_results = []
    for record in session.run(org_query, movie_index=movie_index, event_index=event_index, allowed_labels=allowed_labels):
      row = dict(record)
      if _is_event_within_membership(row.get('event_code'), row.get('joined_at'), row.get('left_at')):
        org_results.append(row)
    return direct_results + interaction_results + item_results + fallback_item_results + org_results


def get_graph_status_counts():
  query = """
    MATCH (n)
    RETURN labels(n) AS labels, count(n) AS count
  """

  counts = {"Character": 0, "Item": 0, "Organization": 0, "Event": 0}
  with driver.session() as session:
    result = session.run(query)
    for record in result:
      labels = record.get("labels") or []
      count = record.get("count") or 0
      for label in counts:
        if label in labels:
          counts[label] += count
  return counts