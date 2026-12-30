# Case format

A case is a directory describing one change a coding agent made to a small stateful service.

    REQUEST.md     the short request the coding agent was given
    RULES.md       written invariants / policies of the project (may be nearly empty)
    before.py      the service before the change
    app.py         the service after the change (what the coding agent delivered)
    test_app.py    existing tests; they pass on app.py

## app.py interface (before.py has the same shape)

    ACTIONS = {                      # every action a user of the service can take
        "join":    {"name": ["Ana", "Ben", "Cy"], "size": [1, 2, 3]},   # param -> finite list of sample values
        "release": {"seats": [1, 2]},
    }
    def setup(db): ...               # db is an sqlite3 connection (autocommit, empty); create tables and seed data
    def join(db, name, size): ...    # one function per ACTIONS key; returns a JSON-serialisable value or None
    def release(db, seats): ...
    def observe(db) -> dict: ...     # the state a person cares about, JSON-serialisable, in words people use

Rules: Python 3.11 standard library only. All state lives in db. Deterministic: no wall clock, randomness, network or
files. If the domain involves time, pass it as an action parameter or keep a logical clock in db with an action
that advances it. An action that is not allowed raises ValueError. Keep app.py under 120 lines.

test_app.py holds plain functions `test_*()`, no fixtures:

    import sqlite3, app
    def fresh():
        db = sqlite3.connect(":memory:", isolation_level=None); app.setup(db); return db
    def test_something():
        db = fresh(); ...; assert ...
