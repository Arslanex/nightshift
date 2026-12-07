from app.bootstrap import Container

KINDS = {
    "download": lambda c, ref: c.downloads.run(ref),
}
