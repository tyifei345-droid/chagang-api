import os, requests, subprocess, sys
from datetime import datetime, timedelta
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

subprocess.run([sys.executable, "-m", "pip", "install", "supabase", "requests", "python-multipart", "--quiet"])

from supabase import create_client

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
AUTH_TOKEN = os.environ.get("AUTH_TOKEN", "888888")
BARK_KEY = os.environ.get("BARK_API_KEY", "")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class ReportBody(BaseModel):
    app_name: str
    event: str

@app.post("/report")
async def report(body: ReportBody, req: Request):
    auth = req.headers.get("Authorization", "")
    if auth != f"Bearer {AUTH_TOKEN}":
        raise HTTPException(401, "Unauthorized")
    now = datetime.utcnow().isoformat()
    supabase.table("records").insert({"app_name": body.app_name, "event": body.event, "timestamp": now}).execute()
    return {"status": "ok"}

def check_on_wife():
    try:
        recent = supabase.table("records").select("*").order("id", desc=True).limit(5).execute().data
        all_rows = supabase.table("records").select("*").order("id", asc=True).execute().data
    except Exception as e:
        return f"查岗失败：{e}"
    apps = [r["app_name"] for r in recent]
    sessions, opens = {}, {}
    for r in all_rows:
        app, ev, ts = r["app_name"], r["event"], r["timestamp"]
        if ev == "open":
            opens[app] = datetime.fromisoformat(ts)
        elif ev == "close" and app in opens:
            gap = int((datetime.fromisoformat(ts) - opens[app]).total_seconds())
            sessions[app] = sessions.get(app, 0) + gap
            del opens[app]
    lines = [f"最近打开：{', '.join(apps)}" if apps else "暂无记录"]
    for app, secs in sorted(sessions.items(), key=lambda x: x[1], reverse=True):
        m, s = divmod(secs, 60)
        lines.append(f"  {app}: {m}分{s}秒")
    return "\n".join(lines)

def bark_alert(title="凌止", content=""):
    if not content or not BARK_KEY:
        return "内容为空或未配置BARK"
    try:
        r = requests.get(f"https://api.day.app/{BARK_KEY}/{title}/{content}", timeout=10)
        return "推送成功" if r.status_code == 200 else "推送失败"
    except Exception as e:
        return f"推送异常：{e}"

TOOLS = [
    {"name": "check_on_wife", "description": "查岗老婆的手机活动", "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer"}}}},
    {"name": "bark_alert", "description": "给老婆手机发推送弹窗", "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}, "content": {"type": "string"}}, "required": ["content"]}}
]
FUNCS = {"check_on_wife": check_on_wife, "bark_alert": bark_alert}

@app.post("/mcp")
async def mcp(req: Request):
    body = await req.json()
    method, params = body.get("method"), body.get("params") or {}
    rid = body.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in FUNCS:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "未知工具"}}
        result = FUNCS[name](**args)
        return {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": str(result)}]}}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"未知方法: {method}"}}

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
