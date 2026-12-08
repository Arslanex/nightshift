from app.features.library import MediaIn
from support import kit, raises, run


def test_browse_lists_newest_first():
    c = kit()
    run(c.library.add(MediaIn("bir", "k1", 1)))
    run(c.library.add(MediaIn("iki", "k2", 2)))
    assert [m.title for m in run(c.library.browse()).items] == ["iki", "bir"]


def test_link_signs_object_url():
    c = kit()
    m = run(c.library.add(MediaIn("bir", "k1", 1)))
    assert "k1?ttl=" in run(c.library.link(m.id)).url


def test_link_unknown_media():
    raises("media_not_found", kit().library.link("nope"))


def test_add_records_media():
    c = kit()
    m = run(c.library.add(MediaIn("bir", "k1", 1)))
    assert run(c.library.browse()).items[0].id == m.id
