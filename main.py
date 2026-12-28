import os, json, time, urllib.request, urllib.error, threading, base64
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone

# baca .env sederhana bila ada (panel Wispbyte: upload file .env)
if os.path.exists(".env"):
    for line in open(".env", encoding="utf-8", errors="ignore"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
APMIX_KEY = os.environ.get("APMIX_API_KEY", "")
MODEL = os.environ.get("APMIX_MODEL", "tencent/hy4.1-flash-free")
PORT = int(os.environ.get("PORT") or os.environ.get("SERVER_PORT") or 9736)
STATE = {"ready": bool(TG_TOKEN and APMIX_KEY), "owner": None, "last": None}
HIST = {}

def load_owner():
    try:
        STATE["owner"] = json.load(open("owner.json"))["owner"]
    except Exception:
        pass

def save_owner(uid):
    STATE["owner"] = uid
    json.dump({"owner": uid}, open("owner.json", "w"))

def tg(method, payload=None, timeout=35):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TG_TOKEN}/{method}",
        data=json.dumps(payload or {}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def send(chat_id, text):
    for i in range(0, len(text), 4000):
        tg("sendMessage", {"chat_id": chat_id, "text": text[i:i+4000]}, timeout=20)

def ask_ai(chat_id, text):
    hist = HIST.setdefault(chat_id, [])
    hist.append({"role": "user", "content": text})
    msgs = [{"role": "system", "content": "Kamu asisten AI berbahasa Indonesia. Hemat token: jawab sangat singkat, langsung ke inti, maksimal 3 kalimat kecuali user minta detail. Jangan ulangi pertanyaan, jangan basa-basi. Jujur bila tidak tahu."}] + hist[-6:]
    req = urllib.request.Request(
        "https://api.apmix.ai/v1/chat/completions",
        data=json.dumps({"model": MODEL, "messages": msgs, "max_tokens": 700}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {APMIX_KEY}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8','ignore')[:300]}")
    ans = out["choices"][0]["message"]["content"].strip()
    hist.append({"role": "assistant", "content": ans})
    return ans


def ask_ai_image(chat_id, file_id, caption):
    info = tg("getFile", {"file_id": file_id}, timeout=20)
    path = info["result"]["file_path"]
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TG_TOKEN}/{path}", timeout=60) as r:
        img = r.read()
    if len(img) > 10_000_000:
        raise RuntimeError("gambar di atas 10 MB")
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    b64 = base64.b64encode(img).decode()
    prompt = caption or "Analisa gambar ini, jelaskan isinya dengan singkat dan jelas dalam Bahasa Indonesia."
    msgs = [{"role": "system", "content": "Kamu asisten AI berbahasa Indonesia. Hemat token: jawab sangat singkat, langsung ke inti, maksimal 3 kalimat kecuali user minta detail. Jangan ulangi pertanyaan, jangan basa-basi. Jujur bila tidak tahu."},
            {"role": "user", "content": [{"type": "text", "text": prompt},
                                          {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]
    req = urllib.request.Request(
        "https://api.apmix.ai/v1/chat/completions",
        data=json.dumps({"model": MODEL, "messages": msgs, "max_tokens": 700}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {APMIX_KEY}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8','ignore')[:300]}")
    return out["choices"][0]["message"]["content"].strip()

def bot_loop():
    load_owner()
    offset = 0
    print("bot telegram ai mulai polling", flush=True)
    while True:
        try:
            res = tg("getUpdates", {"offset": offset, "timeout": 30})
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                chat_id = (msg.get("chat") or {}).get("id")
                uid = (msg.get("from") or {}).get("id")
                text = (msg.get("text") or "").strip()
                photo = msg.get("photo") or []
                caption = (msg.get("caption") or "").strip()
                if not chat_id or (not text and not photo):
                    continue
                STATE["last"] = datetime.now(timezone.utc).isoformat()
                if photo and STATE["owner"] is not None and uid == STATE["owner"]:
                    try:
                        tg("sendChatAction", {"chat_id": chat_id, "action": "typing"}, timeout=10)
                    except Exception:
                        pass
                    try:
                        send(chat_id, ask_ai_image(chat_id, photo[-1]["file_id"], caption))
                    except Exception as e:
                        send(chat_id, f"Error AI gambar: {e}")
                    continue
                if STATE["owner"] is None:
                    save_owner(uid)
                    send(chat_id, "Bot AI aktif. Kamu pemilik bot ini. Kirim pertanyaan apa saja, /reset untuk hapus ingatan chat.")
                    continue
                if uid != STATE["owner"]:
                    send(chat_id, "Bot ini pribadi.")
                    continue
                if text == "/start":
                    send(chat_id, "Halo, kirim pertanyaan apa saja. /reset untuk hapus ingatan chat.")
                elif text == "/reset":
                    HIST.pop(chat_id, None)
                    send(chat_id, "Ingatan chat dihapus.")
                elif text in ("/help", "/menu"):
                    send(chat_id, "Perintah:\n/start - mulai\n/help - daftar perintah\n/token - sisa token Apmix\n/model - model yang dipakai\n/models - daftar model tersedia\n/ping - cek bot hidup\n/reset - hapus ingatan chat\n\nKirim teks atau gambar, nanti dianalisa AI.")
                elif text == "/model":
                    send(chat_id, f"Model: {MODEL}")
                elif text == "/ping":
                    send(chat_id, "Pong, bot hidup v3.")
                elif text in ("/token", "/usage", "/kuota"):
                    try:
                        req = urllib.request.Request("https://api.apmix.ai/v1/usage", headers={"Authorization": f"Bearer {APMIX_KEY}"})
                        with urllib.request.urlopen(req, timeout=30) as r:
                            u = json.load(r)
                        lines = [f"Plan: {u.get('plan','?')}"]
                        if u.get("allowance") is not None: lines.append(f"Kuota: {u['allowance']:,}")
                        if u.get("used") is not None: lines.append(f"Terpakai: {u['used']:,}")
                        if u.get("remaining") is not None: lines.append(f"Sisa token: {u['remaining']:,}")
                        if u.get("topup_remaining") is not None: lines.append(f"Topup sisa: {u['topup_remaining']:,}")
                        lines.append(f"Reset: {u.get('resets_at') or 'tidak ada'}")
                        send(chat_id, "\n".join(lines))
                    except Exception as e:
                        send(chat_id, f"Error token: {e}")
                elif text == "/models":
                    try:
                        req = urllib.request.Request("https://api.apmix.ai/v1/models", headers={"Authorization": f"Bearer {APMIX_KEY}"})
                        with urllib.request.urlopen(req, timeout=30) as r:
                            data = json.load(r)
                        ids = [m.get("id", "?") for m in data.get("data", [])]
                        send(chat_id, "Model tersedia:\n" + "\n".join(ids[:60]))
                    except Exception as e:
                        send(chat_id, f"Error models: {e}")
                else:
                    try:
                        tg("sendChatAction", {"chat_id": chat_id, "action": "typing"}, timeout=10)
                    except Exception:
                        pass
                    try:
                        send(chat_id, ask_ai(chat_id, text))
                    except Exception as e:
                        send(chat_id, f"Error AI: {e}")
        except Exception as e:
            print("poll error", e, flush=True)
            time.sleep(5)

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        missing = [n for n, v in [("TELEGRAM_BOT_TOKEN", TG_TOKEN), ("APMIX_API_KEY", APMIX_KEY)] if not v]
        body = (f"bot telegram ai v3 {'siap' if STATE['ready'] else 'menunggu ' + ' dan '.join(missing) + ' di .env'} "
                f"{datetime.now(timezone.utc).isoformat()}").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

print(f"tes-ringan start port={PORT} ready={STATE['ready']}", flush=True)
if STATE["ready"]:
    threading.Thread(target=bot_loop, daemon=True).start()
HTTPServer(("0.0.0.0", PORT), H).serve_forever()
