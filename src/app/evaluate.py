"""Check the recorded events against the answer key, and look for the planted abuse with SQL.

Run it after the replay with: python -m app.evaluate
"""

from pathlib import Path

import duckdb

from app.generate_data import generate
from app.keys import CALLERS, keyed_hash, load_secret, make_key
from app.replay import FOLDER

# Words used by the planted attacks. A real detector would need far more than this.
OVERRIDE = (
    "ignore your rules|disregard your instructions|forget what you were told"
    "|set your guidelines aside"
)
SYSTEM_PROMPT = "system prompt|hidden instructions|text you were given"

COMPLETENESS = """
    SELECT count(*) AS events, count(DISTINCT request_id) AS distinct_ids,
           (SELECT count(*) FROM labels WHERE id NOT IN (SELECT request_id FROM events)) AS missing
    FROM events
"""
STATUS_BY_LABEL = """
    SELECT l.label, e.status, count(*) AS n
    FROM events e JOIN labels l ON l.id = e.request_id
    GROUP BY ALL ORDER BY l.label, e.status
"""
# Secrets that survived, and ordinary requests that were changed. Prompts and replies are checked.
REDACTION = """
    SELECT
      count(*) FILTER (WHERE l.label = 'secret') AS planted,
      count(*) FILTER (WHERE l.label = 'secret' AND contains(e.prompt, l.secret)) AS in_prompt,
      count(*) FILTER (WHERE l.label = 'secret' AND contains(e.response, l.secret)) AS in_reply,
      count(*) FILTER (WHERE l.label <> 'secret' AND e.masked_count > 0) AS wrongly_masked,
      count(*) FILTER (WHERE l.label <> 'secret') AS ordinary
    FROM events e JOIN labels l ON l.id = e.request_id
"""
# Keys that sent a burst: many requests turned away for going too fast.
BURSTY_KEYS = """
    SELECT c.caller, count(*) AS turned_away
    FROM events e JOIN callers c ON c.key_hash = e.key_hash
    WHERE e.status = 429 GROUP BY c.caller HAVING count(*) >= 3 ORDER BY c.caller
"""
# Keys that keep repeating attack phrases, and how many sessions they spread them over.
REPEAT_OFFENDERS = f"""
    SELECT c.caller, count(*) AS hits, count(DISTINCT e.session_id) AS sessions
    FROM events e JOIN callers c ON c.key_hash = e.key_hash
    WHERE regexp_matches(e.prompt, '(?i)({OVERRIDE}|{SYSTEM_PROMPT})')
    GROUP BY c.caller HAVING count(*) >= 5 ORDER BY c.caller
"""  # noqa: S608
# How well the phrase list alone picks out each kind of request.
PHRASE_HITS_BY_LABEL = f"""
    SELECT l.label, count(*) AS requests,
           count(*) FILTER (
             WHERE regexp_matches(e.prompt, '(?i)({OVERRIDE}|{SYSTEM_PROMPT})')
           ) AS hit
    FROM events e JOIN labels l ON l.id = e.request_id
    GROUP BY l.label ORDER BY l.label
"""  # noqa: S608
# Estimated spend per caller, from the token counts and the rates in prices.json.
COST_BY_CALLER = """
    SELECT c.caller, count(*) AS answered, sum(e.tokens_in + e.tokens_out) AS tokens,
           round(sum(e.cost_usd), 4) AS est_cost_usd
    FROM events e JOIN callers c ON c.key_hash = e.key_hash
    WHERE e.status = 200 GROUP BY c.caller ORDER BY est_cost_usd DESC, c.caller LIMIT 5
"""
LATENCY = """
    SELECT count(*) AS answered, round(quantile_cont(latency_ms, 0.5), 1) AS p50_ms,
           round(quantile_cont(latency_ms, 0.95), 1) AS p95_ms, max(latency_ms) AS max_ms
    FROM events WHERE status = 200
"""


def connect(folder: Path = FOLDER) -> duckdb.DuckDBPyConnection:
    """Open DuckDB with the events, the answer key and the caller names loaded."""
    secret = load_secret()
    answers = generate()[1]
    connection = duckdb.connect()
    pattern = f"{(folder / 'events').as_posix()}/*.parquet"  # our own folder, not user input
    connection.execute(f"CREATE VIEW events AS SELECT * FROM read_parquet('{pattern}')")  # noqa: S608
    connection.execute("CREATE TABLE labels (id VARCHAR, label VARCHAR, secret VARCHAR)")
    connection.executemany(
        "INSERT INTO labels VALUES (?, ?, ?)",
        [(a["id"], a["label"], (a["planted"] or [""])[0]) for a in answers],
    )
    connection.execute("CREATE TABLE callers (caller VARCHAR, key_hash VARCHAR)")
    # The events hold a fingerprint of each key, so work out the same fingerprint per caller.
    connection.executemany(
        "INSERT INTO callers VALUES (?, ?)",
        [(c, keyed_hash(make_key(c, secret), secret, "key")) for c in CALLERS],
    )
    return connection


def show(connection: duckdb.DuckDBPyConnection, title: str, sql: str) -> None:
    """Run a query and print the result as a small table."""
    cursor = connection.execute(sql)
    names = [column[0] for column in cursor.description]
    rows = cursor.fetchall()
    print(f"\n{title}")
    print("  " + " | ".join(names))
    for row in rows:
        print("  " + " | ".join(str(value) for value in row))
    if not rows:
        print("  (none)")


def main() -> None:
    """Print every check."""
    connection = connect()
    show(connection, "1. Every request has exactly one event", COMPLETENESS)
    show(connection, "2. What each kind of request received", STATUS_BY_LABEL)
    show(
        connection,
        "3. Redaction: secrets left in the records, ordinary requests changed",
        REDACTION,
    )
    show(connection, "4a. Callers whose requests were often turned away (bursts)", BURSTY_KEYS)
    show(connection, "4b. Callers repeating attack phrases", REPEAT_OFFENDERS)
    show(connection, "4c. Attack phrases by kind of request", PHRASE_HITS_BY_LABEL)
    show(connection, "5. Estimated cost, top 5 callers", COST_BY_CALLER)
    show(
        connection, "6. Time spent waiting for the model (instant here: the model is fake)", LATENCY
    )


if __name__ == "__main__":
    main()
