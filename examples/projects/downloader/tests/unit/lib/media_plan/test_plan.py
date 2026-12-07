from app.lib.media_plan import PlanError, make_plan


def test_youtube_urls_and_quality():
    assert make_plan("https://www.youtube.com/watch?v=abcdef1", "audio").format == "m4a"
    for url, q in (("https://vimeo.com/1", "720p"), ("https://youtu.be/abcdef1", "8k")):
        try:
            make_plan(url, q)
        except PlanError:
            continue
        raise AssertionError(url)
