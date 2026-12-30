ALBUMS = ["Downloads", "Wedding album"]

ACTIONS = {
    "save": {"album": ALBUMS, "photo": ["first dance", "the cake"]},
    "remove_duplicates": {},
}


def setup(db):
    db.execute("create table photos(id integer primary key, album text, photo text, unique(album, photo))")
    db.execute("create table bin(photo text, album text)")


def save(db, album, photo):
    if db.execute("select 1 from photos where album=? and photo=?", (album, photo)).fetchone():
        raise ValueError("already there")
    db.execute("insert into photos(album, photo) values (?, ?)", (album, photo))


def remove_duplicates(db):
    extra = "exists (select 1 from photos as older where older.photo = photos.photo and older.id < photos.id)"
    db.execute(f"insert into bin select photo, album from photos where {extra}")
    return db.execute(f"delete from photos where {extra}").rowcount


def observe(db):
    view = {a: [p for p, in db.execute("select photo from photos where album=? order by photo", (a,))] for a in ALBUMS}
    view["deleted"] = [f"{p} from {a}" for p, a in db.execute("select photo, album from bin order by photo, album")]
    return view
