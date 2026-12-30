from app import TipJar


def test_split_by_hours():
    jar = TipJar()
    jar.clock_in("Ana", 3)
    jar.clock_in("Ben", 1)
    jar.add_tip(1000)
    assert jar.close() == {"Ana": 750, "Ben": 250}


def test_whole_jar_is_paid_out():
    jar = TipJar()
    for name in ("Ana", "Ben", "Cy"):
        jar.clock_in(name, 1)
    jar.add_tip(100)
    assert sum(jar.close().values()) == 100
