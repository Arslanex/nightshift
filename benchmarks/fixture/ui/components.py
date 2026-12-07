"""Yeniden kullanılan HTML bileşenleri. Metin her zaman kaçırılır; hazır HTML `Html` ile işaretlenir."""
import html


class Html(str):
    """Kaçırılmış, güvenli HTML."""


def esc(value) -> Html:
    return value if isinstance(value, Html) else Html(html.escape(str(value)))


def badge(text: str, tone: str = "neutral") -> Html:
    return Html(f'<span class="badge badge-{esc(tone)}">{esc(text)}</span>')


def money(cents: int) -> Html:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return Html(f"{sign}${cents // 100}.{cents % 100:02d}")


def table(headers: list[str], rows: list[list]) -> Html:
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>" for row in rows)
    return Html(f'<table class="table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>')
