from support import URL, DownloadIn, kit, run

from app.worker.app import drain


def test_drain_runs_queued_download():
    c = kit()
    out = run(c.downloads.request(DownloadIn(URL)))
    assert run(drain(c)) == 1
    assert run(c.downloads.get(out.id)).status == "done"
