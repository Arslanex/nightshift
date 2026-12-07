"""Yüzey şablonlarının gerçek FastAPI ile davranışı: tests/test_archmap.py Surfaces koşturur (FastAPI yoksa atlanır).
Kullanım: python tests/surface_smoke.py <init edilmiş projenin src kökü>"""
import asyncio, sys, types
sys.path.insert(0, sys.argv[1])
from fastapi import APIRouter
from fastapi.testclient import TestClient
from app.bootstrap import build
from app.core.errors import AppError
import importlib
api, admin, webhooks, realtime, mcp, events, cli = (importlib.import_module(f'app.interface.{n}.app') for n in 'api admin webhooks realtime mcp events cli'.split())
from app.interface.http import build as build_http, errors

def mod(name, **kw):
    m = types.ModuleType(f"x.{name}"); m.__dict__.update(kw); return m

r = APIRouter(prefix="/notes")
@r.get("")
async def notes(): return ["a"]
@r.get("/missing")
async def missing(): raise AppError("note_not_found")
api.surface.routers.append(r); errors.STATUS["note_not_found"] = 404
async def paid(c, p): calls.append(("paid", p["id"]))
calls = []
webhooks.HANDLERS.append(mod("stripe", verify=lambda b, h: h.get("sig") == "ok", event_type=lambda p: p["type"], EVENTS={"paid": paid}))
async def ticks(c, params):
    for i in range(2): yield {"n": i}
realtime.HANDLERS.append(mod("clock", CHANNELS={"tick": ticks}))
async def add(c, a): return a["x"] + 1
mcp.HANDLERS.append(mod("calc", TOOLS={"add": add}))
async def ev(c, p): calls.append(("ev", p))
events.HANDLERS.append(mod("notes", TOPICS={"note.created": ev}))
async def ls(c, a): return "listed"
cli.HANDLERS.append(mod("notes", COMMANDS={"notes.list": ls}))

app = build_http(build(), [api.surface, admin.surface, webhooks.surface, realtime.surface, mcp.surface])
t = TestClient(app)
res = {}
res["api"] = t.get("/v1/notes").json() == ["a"]
res["api err map"] = (lambda x: x.status_code == 404 and x.json() == {"error": "note_not_found"})(t.get("/v1/notes/missing"))
res["request_id hdr"] = any(k.lower().startswith("x-request") for k in t.get("/v1/notes").headers)
res["admin mounted"] = t.get("/admin/nothing").status_code == 404
res["webhook bad sig"] = t.post("/webhooks/stripe", json={"type": "paid", "id": 1}, headers={"sig": "no"}).status_code == 401
res["webhook ok"] = t.post("/webhooks/stripe", json={"type": "paid", "id": 7}, headers={"sig": "ok"}).json() == {"ok": True} and ("paid", 7) in calls
res["webhook unknown provider"] = t.post("/webhooks/nope", json={}).status_code == 404
with t.websocket_connect("/realtime/tick") as ws:
    res["ws"] = [ws.receive_json(), ws.receive_json()] == [{"n": 0}, {"n": 1}]
res["mcp catalog"] = t.get("/mcp/").json() == ["add"]
res["mcp call"] = t.post("/mcp/add", json={"x": 2}).json() == 3
res["events"] = asyncio.run(events.dispatch(build(), "note.created", {"id": 1})) == 1
res["cli"] = asyncio.run(cli.run(build(), ["notes.list"])) == "listed"
for k, v in res.items(): print("OK  " if v else "FAIL", k)
sys.exit(0 if all(res.values()) else 1)
