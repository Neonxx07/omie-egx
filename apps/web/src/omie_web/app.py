"""The local, owner-only website: scanner → signal evidence → plan → paper journal.

Server-rendered (Jinja2), Arabic and English (``?lang=ar`` sets a cookie and
``dir="rtl"``). Every POST carries a per-process CSRF token, and every
request must name a local host — a page elsewhere cannot drive this app
through the owner's browser. There is no public route (``settings``).
"""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from omie_web import services
from omie_web.db import make_engine, session_scope
from omie_web.i18n import translator
from omie_web.models import PaperTrade, Plan, SignalRecord
from omie_web.settings import LOCAL_HOSTS, PUBLIC_SITE_ENABLED, Settings

__all__ = ["create_app"]

TEMPLATES = Path(__file__).parent / "templates"


def create_app(settings: Settings, *, loader: Any = None) -> FastAPI:
    assert PUBLIC_SITE_ENABLED is False, "no public mode exists"
    engine = make_engine(settings.database_url)
    factory: sessionmaker[Session] = sessionmaker(engine, expire_on_commit=False)
    templates = Jinja2Templates(directory=str(TEMPLATES))
    csrf = secrets.token_urlsafe(32)
    app = FastAPI(title="OMIE (local)", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next: Any) -> Response:
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in LOCAL_HOSTS:
            return Response("OMIE runs locally only", status_code=400)
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def check(token: str) -> None:
        if not secrets.compare_digest(token, csrf):
            raise HTTPException(status_code=403, detail="invalid form token")

    def render(request: Request, name: str, **ctx: Any) -> HTMLResponse:
        lang = request.query_params.get("lang") or request.cookies.get("lang") or "en"
        lang = lang if lang in ("en", "ar") else "en"
        response = templates.TemplateResponse(
            request, name, {"t": translator(lang), "lang": lang, "dir": "rtl" if lang == "ar" else "ltr",
                            "csrf": csrf, **ctx})
        if "lang" in request.query_params:
            response.set_cookie("lang", lang, httponly=True, samesite="strict")
        return response

    def back(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        with session_scope(factory) as s:
            run = services.latest_scan(s)
            signals = list(run.signals) if run else []
            open_trades = list(s.scalars(select(PaperTrade).where(PaperTrade.status == "open")))
            for t in open_trades:
                _ = t.plan
            return render(request, "index.html", run=run, signals=signals, open_trades=open_trades,
                          track=services.track_record(s), limits=services.get_limits(s))

    @app.post("/scan")
    def run_scan(token: str = Form(...)) -> RedirectResponse:
        check(token)
        with session_scope(factory) as s:
            kwargs = {"loader": loader} if loader else {}
            services.run_scan(s, settings.warehouse_root, **kwargs)
        return back("/")

    @app.get("/signals/{signal_id}", response_class=HTMLResponse)
    def signal_page(request: Request, signal_id: int) -> HTMLResponse:
        with session_scope(factory) as s:
            sig = s.get(SignalRecord, signal_id)
            if sig is None:
                raise HTTPException(404)
            return render(request, "signal.html", sig=sig, run=sig.scan_run)

    @app.get("/plans/new", response_class=HTMLResponse)
    def plan_form(request: Request, signal_id: int | None = None) -> HTMLResponse:
        with session_scope(factory) as s:
            sig = s.get(SignalRecord, signal_id) if signal_id else None
            return render(request, "plan_new.html", sig=sig, limits=services.get_limits(s), error=None)

    @app.post("/plans")
    def make_plan(request: Request, token: str = Form(...), isin: str = Form(...), ticker: str = Form(...),
                  direction: str = Form(...), entry: float = Form(...), stop: float = Form(...),
                  target: float = Form(...), signal_id: str = Form(""), note: str = Form("")) -> Response:
        check(token)
        try:
            with session_scope(factory) as s:
                plan = services.create_plan(s, isin=isin.strip().upper(), ticker=ticker.strip().upper(),
                                            direction=direction, entry=entry, stop=stop, target=target,
                                            signal_id=int(signal_id) if signal_id else None, note=note)
                plan_id = plan.id
        except ValueError as error:
            with session_scope(factory) as s:
                sig = s.get(SignalRecord, int(signal_id)) if signal_id else None
                return render(request, "plan_new.html", sig=sig, limits=services.get_limits(s),
                              error=str(error))
        return back(f"/plans/{plan_id}")

    @app.get("/plans/{plan_id}", response_class=HTMLResponse)
    def plan_page(request: Request, plan_id: int) -> HTMLResponse:
        with session_scope(factory) as s:
            plan = s.get(Plan, plan_id)
            if plan is None:
                raise HTTPException(404)
            trades = list(s.scalars(select(PaperTrade).where(PaperTrade.plan_id == plan_id)))
            return render(request, "plan.html", plan=plan, sig=plan.signal, trades=trades)

    @app.post("/plans/{plan_id}/open")
    def open_trade(plan_id: int, token: str = Form(...)) -> RedirectResponse:
        check(token)
        with session_scope(factory) as s:
            services.open_paper_trade(s, plan_id)
        return back("/journal")

    @app.get("/journal", response_class=HTMLResponse)
    def journal(request: Request) -> HTMLResponse:
        with session_scope(factory) as s:
            trades = list(s.scalars(select(PaperTrade).order_by(PaperTrade.id.desc())))
            for t in trades:
                _ = t.plan
            return render(request, "journal.html", trades=trades, track=services.track_record(s))

    @app.post("/trades/{trade_id}/close")
    def close(trade_id: int, token: str = Form(...), close_price: float = Form(...),
              reason: str = Form("manual")) -> RedirectResponse:
        check(token)
        with session_scope(factory) as s:
            services.close_paper_trade(s, trade_id, close_price, reason)
        return back("/journal")

    @app.get("/settings", response_class=HTMLResponse)
    def limits_page(request: Request) -> HTMLResponse:
        with session_scope(factory) as s:
            return render(request, "settings.html", limits=services.get_limits(s), error=None)

    @app.post("/settings")
    def save_limits(request: Request, token: str = Form(...), capital: float = Form(...),
                    max_loss_pct: float = Form(...), position_cap_pct: float = Form(...)) -> Response:
        check(token)
        try:
            with session_scope(factory) as s:
                services.set_limits(s, capital, max_loss_pct / 100, position_cap_pct / 100)
        except ValueError as error:
            with session_scope(factory) as s:
                return render(request, "settings.html", limits=services.get_limits(s), error=str(error))
        return back("/settings")

    return app
