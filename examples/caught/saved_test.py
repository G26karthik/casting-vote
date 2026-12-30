import json, sqlite3
import app


def fresh():
    db = sqlite3.connect(":memory:", isolation_level=None)
    app.setup(db)
    return db


def step(db, action, **params):
    try:
        return ["ok", json.loads(json.dumps(getattr(app, action)(db, **params)))]
    except ValueError:
        return ["rejected", None]
    except Exception as e:
        return ["crashed", type(e).__name__]


def seen(db):
    return json.loads(json.dumps(app.observe(db)))


MOVES = [('join', {'name': 'Ana', 'size': 2}), ('join', {'name': 'Ben', 'size': 1}), ('cancel', {'seats': 1})]


def outcome(moves):
    db, answer = fresh(), None
    for action, params in moves:
        answer = step(db, action, **params)
    now = seen(db)
    return {'free seats': now.get('free seats'), 'offered a table': now.get('offered a table'), 'waiting': now.get('waiting')}


def test_kept_if_the_first_party_waiting_doesn_t_fit_may_a_small():
    # You decided: If the first party waiting doesn't fit, may a smaller party behind them jump ahead? -> Hold the seats until the first party in line can fit.
    # Fails only if exactly what you turned down comes back.
    assert outcome(MOVES) != {'free seats': 0, 'offered a table': ['Ben (party of 1)'], 'waiting': ['Ana (party of 2)']}


def test_review_if_the_first_party_waiting_doesn_t_fit_may_a_small():
    # Fails when the result is neither what you chose nor what you turned down.
    assert outcome(MOVES) == {'free seats': 1, 'offered a table': [], 'waiting': ['Ana (party of 2)', 'Ben (party of 1)']}


def test_review_if_the_first_party_waiting_doesn_t_fit_may_a_small_order2():
    assert outcome([['join', {'name': 'Ana', 'size': 2}], ['cancel', {'seats': 1}], ['join', {'name': 'Ben', 'size': 1}]]) == {'free seats': 1, 'offered a table': [], 'waiting': ['Ana (party of 2)', 'Ben (party of 1)']}


def test_review_if_the_first_party_waiting_doesn_t_fit_may_a_small_order3():
    assert outcome([['join', {'name': 'Ben', 'size': 1}], ['join', {'name': 'Ana', 'size': 2}], ['cancel', {'seats': 1}]]) == {'free seats': 0, 'offered a table': ['Ben (party of 1)'], 'waiting': ['Ana (party of 2)']}


def test_review_if_the_first_party_waiting_doesn_t_fit_may_a_small_order4():
    assert outcome([['join', {'name': 'Ben', 'size': 1}], ['cancel', {'seats': 1}], ['join', {'name': 'Ana', 'size': 2}]]) == {'free seats': 0, 'offered a table': ['Ben (party of 1)'], 'waiting': ['Ana (party of 2)']}


def test_review_if_the_first_party_waiting_doesn_t_fit_may_a_small_order5():
    assert outcome([['cancel', {'seats': 1}], ['join', {'name': 'Ana', 'size': 2}], ['join', {'name': 'Ben', 'size': 1}]]) == {'free seats': 1, 'offered a table': [], 'waiting': ['Ana (party of 2)', 'Ben (party of 1)']}


def test_review_if_the_first_party_waiting_doesn_t_fit_may_a_small_order6():
    assert outcome([['cancel', {'seats': 1}], ['join', {'name': 'Ben', 'size': 1}], ['join', {'name': 'Ana', 'size': 2}]]) == {'free seats': 1, 'offered a table': [], 'waiting': ['Ben (party of 1)', 'Ana (party of 2)']}
