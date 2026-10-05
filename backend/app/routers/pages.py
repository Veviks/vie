"""Public pages: no sign-in needed. Google's OAuth consent screen links to these."""

from functools import cache
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

CONTACT = "eva.karkar@gmail.com"
PAGES = Path(__file__).parent.parent / "pages"

router = APIRouter(tags=["pages"], include_in_schema=False)


@cache
def render(name: str, title: str) -> str:
    content = (PAGES / f"{name}.html").read_text().format(contact=CONTACT)
    base = (PAGES / "base.html").read_text()
    return base.format(title=title, content=content, contact=CONTACT)


@router.get("/", response_class=HTMLResponse)
def home() -> str:
    return render("home", "Vie")


@router.get("/privacy", response_class=HTMLResponse)
def privacy() -> str:
    return render("privacy", "Privacy policy · Vie")
