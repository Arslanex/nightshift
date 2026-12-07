from support import BROKEN, LONG, URL, DownloadIn, kit, raises, run


def test_request_queues_download():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    assert out.status == "queued" and out.title == "Kedi"
    assert run(c.queue.claim())["ref"] == out.id


def test_request_same_url_returns_existing():
    c = kit()
    a = run(c.downloads.request(DownloadIn(URL)))
    b = run(c.downloads.request(DownloadIn(URL)))
    assert a.id == b.id


def test_request_rejects_non_youtube_url():
    raises("invalid_url", kit().downloads.request(DownloadIn("https://example.com/x")))


def test_request_rejects_too_long_video():
    raises("video_too_long", kit().downloads.request(DownloadIn(LONG)))


def test_run_stores_and_adds_to_library():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    run(c.downloads.run(out.id))
    done = run(c.downloads.get(out.id))
    assert done.status == "done" and done.media_id
    assert run(c.library.browse()).items[0].title == "Kedi"


def test_run_skips_cancelled():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    run(c.downloads.cancel(out.id))
    run(c.downloads.run(out.id))
    assert run(c.library.browse()).items == []


def test_run_marks_failed_on_fetch_error():
    c = kit()
    out = run(c.downloads.request(DownloadIn(BROKEN)))
    raises("fetch_failed", c.downloads.run(out.id))
    assert run(c.downloads.get(out.id)).status == "failed"


def test_get_returns_status():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    assert run(c.downloads.get(out.id)).status == "queued"


def test_get_unknown_id():
    raises("download_not_found", kit().downloads.get("nope"))


def test_cancel_pending():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    assert run(c.downloads.cancel(out.id)).status == "cancelled"


def test_cancel_unknown_id():
    raises("download_not_found", kit().downloads.cancel("nope"))


def test_cancel_finished_download():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    run(c.downloads.run(out.id))
    raises("already_finished", c.downloads.cancel(out.id))
