import os, json, time, re, io, zipfile, csv as csvmod, html as htmlmod, urllib.request, urllib.error, urllib.parse, threading, base64, uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone, timedelta

# baca .env sederhana bila ada (panel Wispbyte: upload file .env)
if os.path.exists(".env"):
    for line in open(".env", encoding="utf-8", errors="ignore"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
APMIX_KEY = os.environ.get("APMIX_API_KEY", "")
MODEL = os.environ.get("APMIX_MODEL", "deepseek-v4.1-flash-1214-free")
MODEL_PILIHAN = {  # nama pilihan -> (jalur, model)
    "deepseek": ("apmix", "deepseek-v4.1-flash-1214-free"),
    "hy4": ("apmix", "tencent/hy4.1-flash-free"),
    "kilo": ("kilo", "kilo-auto/free"),
}
PILIHAN_CHAT = {}  # chat_id -> "deepseek" | "hy4" | "kilo" (default deepseek)
KILO_VISION = ["particle-ai/particle-1:free",
               "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
               "nvidia/nemotron-3.5-super-vl:free",
               "openrouter/free"]
# OVH AI Endpoints anonim (tanpa key), vision terbukti 2 Jan 2027 baca chart XAUUSD H1.
OVH_VISION = ["qwen3-vl-30b-a3b",
              "Qwen2.5-VL-72B-Instruct",
              "Mistral-Small-3.2-24B-Instruct-2506"]
PORT = int(os.environ.get("PORT") or os.environ.get("SERVER_PORT") or 9736)
START = time.time()
STATE = {"ready": bool(TG_TOKEN and APMIX_KEY), "owner": None, "last": None}
HIST = {}
MODE = {}  # chat_id -> "singkat" | "detail"
FORMAT_TELEGRAM = (" Format Telegram teks polos: TANPA markdown, tanpa **tebal**, tanpa # heading, "
                   "tanpa tabel, tanpa code fence. Daftar pakai nomor sederhana 1. 2. 3. "
                   "Kalimat harus utuh sampai selesai, jangan berhenti di tengah kalimat. "
                   "Jawab inti dulu, baru penjelasan singkat bila perlu. JANGAN kirim kode mentah, JSON mentah, "
                   "atau salinan isi halaman, kecuali user memang minta kode. Ringkas hasilnya dengan kata sendiri.")
SYS_SINGKAT = ("Kamu asisten AI berbahasa Indonesia. Hemat token: jawab sangat singkat, langsung ke inti, "
               "maksimal 3 kalimat kecuali user minta detail. Jangan ulangi pertanyaan, jangan basa-basi. "
               "Jujur bila tidak tahu. Bot ini BISA browsing: chat berisi link, github/repo, atau kata "
               "cari/buka otomatis diambilkan halamannya oleh bot, jadi jangan pernah bilang tidak bisa "
               "browsing atau tidak bisa buka GitHub. Yang belum bisa: download dan kirim file video."
               + FORMAT_TELEGRAM)
SYS_DETAIL = ("Kamu asisten AI berbahasa Indonesia yang membantu. Jawab lengkap, jelas, dan terstruktur "
              "bila perlu. Jujur bila tidak tahu, jangan mengarang. Bot ini BISA browsing: chat berisi "
              "link, github/repo, atau kata cari/buka otomatis diambilkan halamannya oleh bot, jadi "
              "jangan pernah bilang tidak bisa browsing atau tidak bisa buka GitHub. Yang belum bisa: "
              "download dan kirim file video." + FORMAT_TELEGRAM)

# Pengetahuan trading adaptasi ringkas dari skill GitHub berlisensi bebas:
# tradermonty/claude-trading-skills (MIT), SKE-Labs/agent-trading-skills (Apache-2.0),
# staskh/trading_skills (MIT), mahmoud20138/Tradecraft (MIT). Ditulis ulang, bukan salinan.
TRADING_SKILL = (
 " SKILL TRADING (pakai hanya untuk pertanyaan/analisa trading): "
 "1) Struktur dulu: tren dari HH/HL (naik) atau LH/LL (turun), timeframe besar menentukan bias, "
 "timeframe kecil hanya timing; sebut support/resistance dari swing dan area reaksi harga, bukan angka karangan. "
 "2) Pola chart/candle hanya valid di lokasi penting (S/R, tren) dan perlu konfirmasi penutupan candle; "
 "satu pola saja bukan sinyal. "
 "3) Indikator sebagai konfirmasi confluence, bukan penentu tunggal: EMA20/50/200 arah tren, RSI momentum/divergensi, "
 "MACD momentum, ATR volatilitas untuk jarak stop, VWAP/ADX bila relevan. Jangan mengarang nilai indikator yang tidak terlihat/diberikan. "
 "4) Setiap skenario wajib: bias, area entry, invalidasi/stop loss, target, rasio risk:reward; RR di bawah 1:2 atau data kurang = no-trade/watch. "
 "5) Risk management: risiko per trade kecil (umum 0,5-1% modal), position size = risiko uang / jarak stop, "
 "stop berbasis struktur/ATR bukan asal, perhatikan drawdown, korelasi posisi, dan biaya spread/slippage. "
 "6) Sentiment/berita/kalender ekonomi hanya konteks, bukan alasan entry sendirian; waspadai rilis besar. "
 "7) Backtest/strategi: aturan harus jelas tanpa diskresi, uji out-of-sample/walk-forward, stress slippage, "
 "waspada overfitting; hasil backtest bukan jaminan. "
 "8) Selalu beri skenario lawan dan syarat batalnya, akhiri catatan bukan saran finansial. "
 "Jangan memberi sinyal pasti, jangan menjanjikan profit.")
TRADING_RE = re.compile(r"(?i)\b(trading|chart|xauusd|gold|emas|forex|btc|bitcoin|crypto|saham|support|resistance|"
                        r"rsi|macd|ema|candle|backtest|risk reward|stop loss|take profit|entry|breakout|"
                        r"sentimen|fear and greed|indikator|analisa teknikal|teknikal)\b")

HELP = ("Perintah:\n"
        "/help - daftar perintah\n"
        "/token - sisa token Apmix\n"
        "/gambar <deskripsi> - buat gambar AI gratis\n"
        "/txt <isi> - kirim isi sebagai file txt\n"
        "/txtai <perintah> - jawaban AI sebagai file txt\n"
        "/pdf /docx /xlsx /csv /md /json /html <perintah> - file format itu\n"
        "/ringkas <teks> - ringkas teks\n"
        "/terjemah <teks> - terjemahkan (otomatis arahnya)\n"
        "/singkat - mode hemat token (default)\n"
        "/detail - mode jawaban lengkap\n"
        "/model [kilo|deepseek|hy4] - lihat/ganti model chat\n"
        "analisa xauusd - analisa multi-timeframe M15/H1/H4/D1 dari data terbaru, tanpa screenshot\n"
        "/models - daftar model tersedia\n"
        "/artikel <topik> - tulis artikel\n"
        "/agent <tugas> - agen AI pakai alat: web, GitHub, file, gambar\n"
        "/gratis [kategori] - cari semua gratisan internet terbaru\n"
        "/riset <topik> - riset dari web + sumber\n"
        "/github <kata kunci> - cari repo GitHub\n"
        "/buka <url> - buka dan ringkas halaman web\n"
        "/lagu <tema> - buat lirik lagu + chord\n"
        "/status - status bot dan uptime\n"
        "/ping - cek bot hidup\n"
        "/id - id Telegram kamu\n"
        "/reset - hapus ingatan chat\n\n"
        "Kirim teks untuk chat, foto untuk dianalisa, atau file teks (.txt/.md/.json/.csv/.log) untuk dibaca AI.\n"
        "Chat biasa yang ada link, github/repo, atau kata cari/buka otomatis browsing, tidak perlu /agent.")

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

def rapikan(text):
    """Markdown model -> teks polos Telegram yang jelas dibaca."""
    t = str(text or "").replace("\\n", "\n").strip()
    mfin = re.search(r'"final"\s*:\s*"(.*)', t, re.S)
    if t.startswith("{") and mfin:
        t = re.sub(r'"\}?\s*$', "", mfin.group(1)).replace('\\"', '"')
    elif t.startswith("{") and '"tool"' in t:
        return "Agen bingung format. Coba ulangi tugasnya lebih spesifik."
    t = re.sub(r"```[a-zA-Z0-9_-]*\n?", "", t)                 # code fence
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 \2", t)  # link markdown
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t, flags=re.S)        # **tebal**
    t = re.sub(r"__(.+?)__", r"\1", t, flags=re.S)
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", t)               # heading
    t = re.sub(r"(?m)^\s*>\s?", "", t)                        # kutipan
    t = re.sub(r"(?m)^\s*\|?[\s:|-]+\|[\s:|-]*$", "", t)     # garis tabel
    t = re.sub(r"(?m)^\s*\|\s*", "", t)
    t = re.sub(r"[ \t]*\|[ \t]*", " - ", t) if "|" in t else t
    t = re.sub(r"(?m)[ \t]*-[ \t]*$", "", t)
    t = t.replace("`", "")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip() or "(kosong)"

def looks_raw(text):
    """True bila teks itu kode/JSON/HTML mentah panjang, bukan jawaban jelas."""
    t = str(text or "").strip()
    if len(t) < 400:
        return bool(re.match(r'^\{\s*"(final|tool|args)"', t))
    if re.match(r'^\{\s*"(final|tool|args)"', t):
        return True
    if t.startswith("```") and len(t) > 800:
        return True
    baris = [b for b in t.splitlines() if b.strip()]
    if not baris:
        return False
    kode = sum(1 for b in baris if re.match(
        r'\s*(def |class |import |from |function |const |let |var |public |private |#include|</?[a-z]+[ >]|\{|\}|;)', b)
        or b.rstrip().endswith(("{", "}", ";")))
    simbol = sum(t.count(c) for c in "{}();<>=") / max(len(t), 1)
    return kode / len(baris) > 0.35 or simbol > 0.06

def jelaskan_ulang(text):
    """Kode/JSON mentah dari model ditulis ulang jadi jawaban jelas; gagal = potong rapi."""
    try:
        ans = apmix_chat([
            {"role": "system", "content": "Ubah isi berikut jadi jawaban jelas Bahasa Indonesia teks polos untuk Telegram. "
             "Inti saja, maksimal 8 baris, tanpa kode mentah, tanpa JSON, tanpa markdown. "
             "Bila isinya daftar hasil, sebutkan nama dan linknya saja."},
            {"role": "user", "content": str(text)[:6000]}], 1200)
        if ans and not looks_raw(ans):
            return ans
    except Exception:
        pass
    bersih = rapikan(text)
    return bersih[:1000].rstrip() + ("\n\n(Jawaban aslinya kode mentah panjang, kupotong. Minta lebih spesifik bila perlu detailnya.)" if len(bersih) > 1000 else "")


def send(chat_id, text):
    text = rapikan(text)
    while text:
        if len(text) <= 4000:
            potong, text = text, ""
        else:
            batas = text.rfind("\n", 0, 4000)
            if batas < 1000:
                batas = text.rfind(" ", 0, 4000)
            if batas < 1000:
                batas = 4000
            potong, text = text[:batas].strip(), text[batas:].strip()
        tg("sendMessage", {"chat_id": chat_id, "text": potong}, timeout=20)

def typing(chat_id):
    try:
        tg("sendChatAction", {"chat_id": chat_id, "action": "typing"}, timeout=10)
    except Exception:
        pass

def send_status(chat_id, text):
    try:
        res = tg("sendMessage", {"chat_id": chat_id, "text": text}, timeout=20)
        return (res.get("result") or {}).get("message_id")
    except Exception:
        return None

def delete_status(chat_id, message_id):
    if not message_id:
        return
    try:
        tg("deleteMessage", {"chat_id": chat_id, "message_id": message_id}, timeout=10)
    except Exception:
        pass

def apmix_chat(msgs, max_tokens, model=None):
    model = model or MODEL
    body = json.dumps({"model": model, "messages": msgs, "max_tokens": max_tokens}).encode()
    last = None
    for attempt in range(3):
        req = urllib.request.Request(
            "https://api.apmix.ai/v1/chat/completions", data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {APMIX_KEY}"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.load(r)
            _c = out["choices"][0]["message"].get("content") or ""
            if isinstance(_c, list):
                _c = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in _c)
            ans = str(_c).strip()
            # Jawaban terpotong batas token: sambung, jangan kirim setengah kalimat.
            sambung = 0
            while ans and out["choices"][0].get("finish_reason") == "length" and sambung < 2:
                sambung += 1
                msgs2 = msgs + [{"role": "assistant", "content": ans},
                                {"role": "user", "content": "Lanjutkan persis dari potongan terakhir sampai kalimat dan jawaban selesai. Jangan ulangi bagian sebelumnya, jangan mulai dari awal."}]
                req2 = urllib.request.Request(
                    "https://api.apmix.ai/v1/chat/completions",
                    data=json.dumps({"model": model, "messages": msgs2, "max_tokens": max_tokens}).encode(),
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {APMIX_KEY}"}, method="POST")
                with urllib.request.urlopen(req2, timeout=120) as r:
                    out = json.load(r)
                _c2 = out["choices"][0]["message"].get("content") or ""
                if isinstance(_c2, list):
                    _c2 = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in _c2)
                lanjut = str(_c2).strip()
                if not lanjut:
                    break
                ans = ans + ("" if ans.endswith((" ", "\n")) or lanjut.startswith((" ", "\n", ".", ",", "!", "?")) else " ") + lanjut
            if ans:
                return ans
            if attempt == 2:
                raise RuntimeError("AI membalas kosong, coba kirim lagi atau pakai /detail")
            # Kosong biasanya token habis di penalaran: naikkan batas + paksa jawab sekarang.
            msgs = msgs + [{"role": "user", "content": "Balas sekarang dengan jawaban akhir yang jelas dan ringkas. Jangan kosong, jangan berpikir panjang."}]
            body = json.dumps({"model": model, "messages": msgs, "max_tokens": max(max_tokens, 2000) * (attempt + 2)}).encode()
            time.sleep(2)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:300]
            last = RuntimeError(f"HTTP {e.code}: {detail}")
            if e.code not in (429, 500, 502, 503) or attempt == 2:
                raise last
            time.sleep(3)
    raise last

def kilo_chat(msgs, max_tokens, model="kilo-auto/free"):
    """Kilo AI Gateway anonim, tanpa key, model :free saja."""
    body = json.dumps({"model": model, "messages": msgs, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(
        "https://ai-gateway.kilo.ai/api/v1/chat/completions", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)
    _c = out["choices"][0]["message"].get("content") or ""
    if isinstance(_c, list):
        _c = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in _c)
    ans = str(_c).strip()
    if not ans:
        raise RuntimeError("Kilo membalas kosong, coba lagi")
    return ans

def ovh_chat(msgs, max_tokens, model):
    """OVH AI Endpoints anonim, tanpa key (2 RPM/IP/model)."""
    body = json.dumps({"model": model, "messages": msgs, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(
        "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.load(r)
    _c = out["choices"][0]["message"].get("content") or ""
    if isinstance(_c, list):
        _c = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in _c)
    ans = str(_c).strip()
    if not ans:
        raise RuntimeError("OVH membalas kosong, coba lagi")
    return ans

def model_aktif(chat_id):
    return PILIHAN_CHAT.get(chat_id, "deepseek")

def chat_router(chat_id, msgs, max_tokens):
    jalur, model = MODEL_PILIHAN[model_aktif(chat_id)]
    if jalur == "kilo":
        return kilo_chat(msgs, max_tokens, model)
    try:
        return apmix_chat(msgs, max_tokens, model)
    except Exception as e:
        print("apmix gagal, fallback kilo:", e, flush=True)
        return kilo_chat(msgs, max_tokens, "kilo-auto/free")

def sys_prompt(chat_id, text=""):
    base = SYS_DETAIL if MODE.get(chat_id) == "detail" else SYS_SINGKAT
    return base + TRADING_SKILL if TRADING_RE.search(text or "") else base

def max_tok(chat_id):
    return 3000 if MODE.get(chat_id) == "detail" else 1500

def ask_ai(chat_id, text):
    hist = HIST.setdefault(chat_id, [])
    hist.append({"role": "user", "content": text})
    msgs = [{"role": "system", "content": sys_prompt(chat_id, text)}] + hist[-6:]
    ans = chat_router(chat_id, msgs, max_tok(chat_id))
    if looks_raw(ans) and not re.search(r"(?i)\b(kode|script|program|html|json|css|python|javascript|rust|php)\b", text):
        ans = jelaskan_ulang(ans)
    hist.append({"role": "assistant", "content": ans})
    del hist[:-12]
    return ans

def tg_file_bytes(file_id, limit=10_000_000):
    info = tg("getFile", {"file_id": file_id}, timeout=20)
    path = info["result"]["file_path"]
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TG_TOKEN}/{path}", timeout=60) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError(f"file di atas {limit // 1_000_000} MB")
    return path, data

def ask_ai_image(chat_id, file_id, caption):
    path, img = tg_file_bytes(file_id)
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    b64 = base64.b64encode(img).decode()
    prompt = ("Analisa gambar ini dalam Bahasa Indonesia. Kalau ini chart trading, urutkan: "
              "1) tren dan struktur HH/HL atau LH/LL, 2) support/resistance yang terlihat, "
              "3) pola chart/candle dan konfirmasinya, 4) indikator yang TERLIHAT saja (EMA/RSI/MACD/ATR/VWAP), "
              "jangan mengarang angka, 5) skenario utama dan lawan beserta invalidasi, area entry, stop, target, "
              "dan perkiraan RR bila angkanya terbaca, 6) status valid/watch/no-trade (RR di bawah 1:2 = no-trade). "
              "Akhiri catatan bukan saran finansial. Kalau bukan chart, jelaskan isinya singkat dan jelas.")
    # Caption "/agent analisa ini" tetap masuk vision, awalan perintah dibuang.
    caption = re.sub(r"(?i)^/agent\b\s*", "", caption or "").strip()
    if caption:
        prompt += " Permintaan user: " + caption
    msgs = [{"role": "system", "content": sys_prompt(chat_id, "chart trading " + caption)},
            {"role": "user", "content": [{"type": "text", "text": prompt},
                                          {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]
    mt = max(max_tok(chat_id), 2000)
    # Rantai fallback berurutan + retry: hy4 Apmix (multimodal) -> OVH anonim -> Kilo :free.
    jalur = [("hy4 Apmix", lambda: apmix_chat(msgs, mt, "tencent/hy4.1-flash-free"))]
    jalur += [(f"OVH {m}", (lambda m=m: ovh_chat(msgs, mt, m))) for m in OVH_VISION]
    jalur += [(f"Kilo {m}", (lambda m=m: kilo_chat(msgs, mt, m))) for m in KILO_VISION]
    last = None
    for nama, fn in jalur:
        for attempt in range(2):
            try:
                return fn()
            except Exception as e:
                last = e
                kode = getattr(e, "code", None)
                # 503/429/5xx flaky: retry sekali; error lain langsung jalur berikutnya.
                if attempt == 0 and (kode in (429, 500, 502, 503) or "503" in str(e) or "429" in str(e)):
                    time.sleep(3)
                    continue
                break
    raise RuntimeError(f"vision gagal semua jalur (hy4/OVH/Kilo): {last}")
def send_photo(chat_id, img, caption):
    boundary = uuid.uuid4().hex
    parts = []
    for name, val in [("chat_id", str(chat_id)), ("caption", caption[:1000])]:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode())
    parts.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"gambar.jpg\"\r\n"
                  "Content-Type: image/jpeg\r\n\r\n").encode() + img + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto", data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def send_document(chat_id, filename, data, caption="", ctype="text/plain"):
    boundary = uuid.uuid4().hex
    parts = []
    for name, val in [("chat_id", str(chat_id)), ("caption", caption[:1000])]:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode())
    parts.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{filename}\"\r\n"
                  "Content-Type: "+ctype+"\r\n\r\n").encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendDocument", data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def make_pdf(text):
    lines=[]
    for para in text.split("\n"):
        while len(para)>95:
            cut=para.rfind(" ",0,95)
            if cut<20: cut=95
            lines.append(para[:cut]); para=para[cut:].strip()
        lines.append(para)
    pages=[lines[i:i+45] for i in range(0,len(lines),45)] or [[]]
    objs=[]; page_ids=[]
    content_ids=[]
    # object 1 catalog, 2 pages, 3 font, then per page: page, content
    for i,page in enumerate(pages):
        pid=4+i*2; cid=pid+1; page_ids.append(pid); content_ids.append(cid)
    def esc(t):
        return t.encode("latin-1","replace").decode("latin-1").replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids=" ".join(f"{i} 0 R" for i in page_ids)
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for page in pages:
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents "+str(content_ids[len(objs)//2-1] if False else 0).encode()+b" 0 R >>")
        stream=["BT /F1 11 Tf 50 790 Td 14 TL"]
        for ln in page:
            stream.append(f"({esc(ln)}) Tj T*")
        stream.append("ET")
        data="\n".join(stream).encode("latin-1","replace")
        objs.append(b"<< /Length "+str(len(data)).encode()+b" >>\nstream\n"+data+b"\nendstream")
    # fix Contents refs
    for i,cid in enumerate(content_ids):
        idx=3+i*2
        objs[idx]=objs[idx].replace(b"/Contents 0 0 R", f"/Contents {cid} 0 R".encode())
    out=bytearray(b"%PDF-1.4\n"); offsets=[]
    for i,obj in enumerate(objs,1):
        offsets.append(len(out))
        out+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    xref=len(out)
    out+=f"xref\n0 {len(objs)+1}\n".encode()+b"0000000000 65535 f \n"
    for o in offsets:
        out+=f"{o:010d} 00000 n \n".encode()
    out+=f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)

def make_docx(text):
    paras="".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{htmlmod.escape(ln)}</w:t></w:r></w:p>" for ln in text.split("\n"))
    doc=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+paras+'</w:body></w:document>')
    ct=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
          '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",ct); z.writestr("_rels/.rels",rels); z.writestr("word/document.xml",doc)
    return buf.getvalue()

def make_xlsx(csv_text):
    rows=list(csvmod.reader(io.StringIO(csv_text)))
    if not rows: rows=[["kosong"]]
    def col(n):
        r=""
        n+=1
        while n: n,rem=divmod(n-1,26); r=chr(65+rem)+r
        return r
    sheet_rows=""
    for ri,row in enumerate(rows,1):
        cells=""
        for ci,val in enumerate(row):
            cells+=f'<c r="{col(ci)}{ri}" t="inlineStr"><is><t xml:space="preserve">{htmlmod.escape(str(val))}</t></is></c>'
        sheet_rows+=f'<row r="{ri}">{cells}</row>'
    sheet=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+sheet_rows+'</sheetData></worksheet>')
    wb=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
    ct=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
    rels=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
          '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    wbrels=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",ct); z.writestr("_rels/.rels",rels)
        z.writestr("xl/workbook.xml",wb); z.writestr("xl/_rels/workbook.xml.rels",wbrels)
        z.writestr("xl/worksheets/sheet1.xml",sheet)
    return buf.getvalue()

FILE_TYPES={
 "txt":("zoara.txt","text/plain"),"md":("zoara.md","text/markdown"),
 "csv":("zoara.csv","text/csv"),"json":("zoara.json","application/json"),
 "html":("zoara.html","text/html"),"pdf":("zoara.pdf","application/pdf"),
 "docx":("zoara.docx","application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
 "xlsx":("zoara.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}
def kirim_file_ai(chat_id, ext, perintah):
    typing(chat_id)
    fmt={"csv":"Keluarkan HANYA data CSV valid dengan baris header, tanpa penjelasan, tanpa code fence.",
         "xlsx":"Keluarkan HANYA data CSV valid dengan baris header, tanpa penjelasan, tanpa code fence.",
         "json":"Keluarkan HANYA JSON valid, tanpa penjelasan, tanpa code fence.",
         "html":"Keluarkan HANYA dokumen HTML lengkap sederhana, tanpa code fence.",
         "md":"Keluarkan dalam format Markdown rapi, tanpa code fence pembungkus."}.get(ext,"")
    isi=ask_ai(chat_id,(perintah+("\n"+fmt if fmt else "")).strip())
    isi=re.sub(r"^```[a-z]*\n|```$","",isi.strip(),flags=re.M).strip()
    nama,ctype=FILE_TYPES[ext]
    if ext=="pdf": data=make_pdf(isi)
    elif ext=="docx": data=make_docx(isi)
    elif ext=="xlsx": data=make_xlsx(isi)
    else: data=isi.encode()
    send_document(chat_id,nama,data,f"File {ext} dari Zoara",ctype)


def web_riset(topik):
    q=urllib.parse.quote(topik)
    req=urllib.request.Request(f"https://www.bing.com/search?q={q}&count=8",
        headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"})
    data=urllib.request.urlopen(req,timeout=30).read().decode("utf-8","ignore")
    items=[]
    for u,t in re.findall(r'<h2[^>]*><a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',data):
        u=htmlmod.unescape(u); t=htmlmod.unescape(re.sub("<[^>]+>","",t)).strip()
        m=re.search(r"[?&]u=a1([A-Za-z0-9_-]+)",u)
        if m:
            try:
                raw=m.group(1).replace("-","+").replace("_","/")
                u=base64.b64decode(raw+"="*(-len(raw)%4)).decode("utf-8","ignore")
            except Exception: pass
        if u.startswith("http") and "bing.com" not in u:
            items.append((t,u))
        if len(items)>=5: break
    sumber=[]
    for t,u in items[:3]:
        isi=""
        try:
            r2=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"})
            page=urllib.request.urlopen(r2,timeout=20).read(400000).decode("utf-8","ignore")
            page=re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>"," ",page)
            isi=htmlmod.unescape(re.sub(r"\s+"," ",re.sub("<[^>]+>"," ",page))).strip()[:3000]
        except Exception:
            pass
        sumber.append(f"Judul: {t}\nURL: {u}\nIsi: {isi}")
    return items, "\n\n".join(sumber)


def github_cari(q):
    url="https://api.github.com/search/repositories?q="+urllib.parse.quote(q)+"&sort=stars&order=desc&per_page=8"
    req=urllib.request.Request(url,headers={"User-Agent":"zoara-bot","Accept":"application/vnd.github+json"})
    with urllib.request.urlopen(req,timeout=30) as r:
        d=json.load(r)
    lines=[f"Hasil GitHub untuk: {q}"]
    for it in d.get("items",[]):
        lines.append(f"\n{it['full_name']} ★{it.get('stargazers_count',0)}"
                     f"\n{it.get('description') or '-'}"
                     f"\n{it['html_url']}")
    return "\n".join(lines) if len(lines)>1 else "Tidak ketemu repo untuk: "+q

GITHUB_REPO_RE = re.compile(r"github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/?#\s]|$)")

def github_repo_info(u):
    """Info repo ringkas via API GitHub: metadata, bahasa, struktur, README."""
    m = GITHUB_REPO_RE.search(u or "")
    if not m:
        return None
    owner, repo = m.group(1), m.group(2).rstrip(".")
    if owner in ("features", "topics", "search", "login", "join", "explore", "marketplace", "settings", "orgs", "users"):
        return None
    def api(path, raw=False):
        req = urllib.request.Request("https://api.github.com" + path, headers={
            "User-Agent": "zoara-bot",
            "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read(300000)
        return data.decode("utf-8", "ignore") if raw else json.loads(data)
    d = api(f"/repos/{owner}/{repo}")
    lines = [f"Repo: {d.get('full_name')}",
             f"Deskripsi: {d.get('description') or '-'}",
             f"Bintang: {d.get('stargazers_count', 0)}, fork: {d.get('forks_count', 0)}, isu terbuka: {d.get('open_issues_count', 0)}",
             f"Bahasa utama: {d.get('language') or '-'}, lisensi: {(d.get('license') or {}).get('spdx_id') or '-'}",
             f"Branch utama: {d.get('default_branch')}, ukuran: {d.get('size', 0)} KB, update terakhir: {str(d.get('pushed_at'))[:10]}",
             f"URL: {d.get('html_url')}"]
    try:
        langs = api(f"/repos/{owner}/{repo}/languages")
        total = sum(langs.values()) or 1
        lines.append("Bahasa: " + ", ".join(f"{k} {v * 100 // total}%" for k, v in list(langs.items())[:6]))
    except Exception:
        pass
    try:
        tree = api(f"/repos/{owner}/{repo}/git/trees/{d.get('default_branch') or 'main'}?recursive=1")
        paths = [t["path"] for t in tree.get("tree", []) if t.get("type") == "blob"]
        atas = sorted({p.split("/")[0] for p in paths})
        lines.append(f"Total file: {len(paths)}")
        lines.append("Folder/file atas: " + ", ".join(atas[:40]))
        penting = [p for p in paths if re.search(r"(?i)(^|/)(readme|build\.gradle|settings\.gradle|package\.json|cargo\.toml|requirements|dockerfile|\.github/workflows/)", p)]
        if penting:
            lines.append("File penting: " + ", ".join(penting[:25]))
    except Exception:
        try:
            tree = api(f"/repos/{owner}/{repo}/git/trees/{d.get('default_branch') or 'main'}")
            atas = sorted(t["path"] for t in tree.get("tree", []))
            if atas:
                lines.append("Folder/file atas: " + ", ".join(atas[:40]))
        except Exception:
            pass
    try:
        readme = api(f"/repos/{owner}/{repo}/readme", raw=True)
        readme = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", readme)
        readme = re.sub(r"\n{3,}", "\n\n", readme).strip()
        if readme:
            lines.append("\nREADME (potongan):\n" + readme[:3500])
    except Exception:
        pass
    return "\n".join(lines)[:7000]

def buka_url(u):
    if not u.startswith("http"): u="https://"+u
    req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"})
    page=urllib.request.urlopen(req,timeout=30).read(600000).decode("utf-8","ignore")
    page=re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>"," ",page)
    return htmlmod.unescape(re.sub(r"\s+"," ",re.sub("<[^>]+>"," ",page))).strip()[:8000]


AGENT_SYS = """Kamu agen AI. Selesaikan tugas user memakai alat yang tersedia, langkah demi langkah.
Alat:
- web_search {"query": "..."} cari di internet, hasil berisi judul, URL, dan isi 3 sumber teratas
- buka_url {"url": "..."} buka halaman web, hasil teks halamannya
- github {"query": "..."} cari repo GitHub
- hitung {"expr": "2+3*4"} hitung matematika
- buat_file {"ext": "txt|pdf|docx|xlsx|csv|md|json|html", "isi": "isi lengkap file"} kirim file ke user
- buat_gambar {"prompt": "..."} buat dan kirim gambar
Balas HANYA satu JSON per langkah, tanpa teks lain:
{"tool": "nama_alat", "args": {...}}
atau bila selesai:
{"final": "jawaban akhir Bahasa Indonesia teks polos tanpa markdown/**tebal**/heading/tabel, daftar nomor sederhana, kalimat utuh tidak terpotong, cantumkan URL sumber bila pakai web"}
Maksimal 5 langkah alat. Hemat: jangan ulangi alat yang sama dengan argumen sama.
WAJIB pakai alat browsing (web_search/buka_url/github) dulu sebelum final untuk tugas yang
menyebut link, github/repo, cari, buka, situs, atau fakta terbaru; jangan jawab dari ingatan.
Kalau alat browsing error atau hasilnya kosong, final harus bilang gagal ambil halaman/hasil web,
JANGAN mengarang isi dan JANGAN bilang tidak bisa browsing.
Kamu tidak bisa download dan kirim file video; bila diminta itu, bilang jujur belum bisa."""

def agent_tool(chat_id, name, args):
    if name == "web_search":
        items, konteks = web_riset(str(args.get("query", "")))
        return konteks[:6000] or "Tidak ada hasil."
    if name == "buka_url":
        u = str(args.get("url", ""))
        info = github_repo_info(u) if "github.com" in u else None
        return (info or buka_url(u))[:6000]
    if name == "github":
        return github_cari(str(args.get("query", "")))[:4000]
    if name == "hitung":
        expr = str(args.get("expr", ""))
        if not re.fullmatch(r"[0-9+\-*/(). %]+", expr):
            return "Ekspresi tidak diizinkan."
        return str(eval(expr, {"__builtins__": {}}, {}))
    if name == "buat_file":
        ext = str(args.get("ext", "txt")).lower()
        if ext not in FILE_TYPES: ext = "txt"
        isi = str(args.get("isi", ""))
        nama, ctype = FILE_TYPES[ext]
        if ext == "pdf": data = make_pdf(isi)
        elif ext == "docx": data = make_docx(isi)
        elif ext == "xlsx": data = make_xlsx(isi)
        else: data = isi.encode()
        send_document(chat_id, nama, data, f"File {ext} dari agen Zoara", ctype)
        return f"File {nama} sudah dikirim ke user."
    if name == "buat_gambar":
        gen_image(chat_id, str(args.get("prompt", "")))
        return "Gambar sudah dibuat dan dikirim ke user."
    return f"Alat tidak dikenal: {name}"

def run_agent(chat_id, tugas):
    msgs = [{"role": "system", "content": AGENT_SYS},
            {"role": "user", "content": tugas}]
    browse_coba = 0
    browse_ok = 0
    browse_error = ""
    def final_atau_gagal(isi):
        # Browsing dicoba tapi semua gagal/kosong: jangan kirim karangan model.
        if browse_coba and not browse_ok:
            detail = f" ({browse_error})" if browse_error else ""
            return ("Gagal ambil halaman/hasil web" + detail +
                    ". Tidak kukarang isinya; coba lagi nanti atau kirim link lain.")
        if looks_raw(isi) and not re.search(r"(?i)\b(kode|script|program|html|json|css|python|javascript|rust|php)\b", tugas):
            return jelaskan_ulang(isi)
        return isi
    for step in range(10):
        raw = apmix_chat(msgs, 3500)
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            obj = json.loads(m.group(0)) if m else {}
        except Exception:
            obj = {}
        if "final" in obj:
            return final_atau_gagal(str(obj["final"]).replace("\\n", "\n"))
        mf = re.search(r'"final"\s*:\s*"(.*)', raw, re.S)
        if mf:
            isi = mf.group(1)
            isi = re.sub(r'"\}?\s*$', '', isi)
            try:
                isi = json.loads('"' + isi.replace('"', '\\"') + '"')
            except Exception:
                isi = isi.replace("\\n", "\n").replace('\\"', '"')
            return final_atau_gagal(isi)
        if "tool" not in obj:
            mt = re.search(r'"tool"\s*:\s*"(\w+)"', raw)
            if mt:
                args = {}
                for k in ("query", "url", "ekspresi", "prompt", "ext"):
                    mk = re.search(r'"' + k + r'"\s*:\s*"([^"]*)"', raw)
                    if mk: args[k] = mk.group(1)
                mi = re.search(r'"isi"\s*:\s*"(.*)', raw, re.S)
                if mi:
                    isi = re.sub(r'"\s*\}\s*\}\s*$', '', mi.group(1))
                    args["isi"] = isi.replace("\\n", "\n").replace('\\"', '"')
                obj = {"tool": mt.group(1), "args": args}
        if "tool" in obj:
            name = str(obj["tool"]); args = obj.get("args") or {}
            try:
                hasil = agent_tool(chat_id, name, args)
            except Exception as e:
                hasil = f"Error alat {name}: {e}"
            if name in ("web_search", "buka_url", "github"):
                browse_coba += 1
                kosong = (not str(hasil).strip()
                          or str(hasil).startswith(("Error alat", "Tidak ada hasil", "Tidak ketemu")))
                if kosong:
                    browse_error = str(hasil).strip()[:200]
                else:
                    browse_ok += 1
            msgs.append({"role": "assistant", "content": raw})
            msgs.append({"role": "user", "content": f"Hasil alat {name}:\n{hasil}\n\nLanjut langkah berikutnya atau final."})
            continue
        return final_atau_gagal("Agen bingung format. Coba ulangi tugasnya lebih spesifik.")
    return final_atau_gagal("Agen berhenti: langkah maksimal tercapai. Coba tugas yang lebih spesifik.")

URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|net|org|io|dev|id|co|ai|app|site|online|info|me|tv|so|to|xyz|gg|cc|live|store|tech|cloud|page|link|pro|fun|top|vip|art|blog|news|gov|edu|ac\.id|co\.id|or\.id|web\.id|my\.id)(?:/\S*)?")
AGENT_KATA_RE = re.compile(
    r"(?i)\b(?:github|repo|repository|cari|carikan|search|buka|bukakan|cek\s+(?:situs|web|website|link|url|halaman)|"
    r"situs|website|internet|terbaru|berita|harga|kurs|cuaca|jadwal|skor|hasil\s+pertandingan|"
    r"hari\s+ini|kemarin|sekarang\s+berapa|rilis|versi\s+terbaru)\b")

def perlu_agent(text):
    """Chat biasa yang harus browsing: link, github/repo, cari/buka, fakta terbaru."""
    t = (text or "").strip()
    if not t or t.startswith("/"):
        return False
    return bool(URL_RE.search(t) or AGENT_KATA_RE.search(t))

# Router hybrid hasil optimasi DSPy 2 Jan 2027 (dev 28 pesan jebakan:
# regex lama 16/28, DSPy 27/28, hybrid zona abu-abu 27/28 dengan call
# LLM hanya 11/28 pesan). Demo seimbang dari trainset DSPy.
ROUTER_DEMO = [
    ("harga emas hari ini berapa", "browsing"),
    ("cuaca di Banjarmasin besok", "browsing"),
    ("skor pertandingan MU semalam", "browsing"),
    ("siapa gubernur Kalimantan Selatan saat ini", "browsing"),
    ("kalau harga 50rb diskon 10 persen jadi berapa", "chat"),
    ("cari makan yuk lapar banget", "chat"),
    ("repo itu maksudnya apa sih", "chat"),
    ("jelaskan cara kerja internet secara sederhana", "chat"),
]
ABU_BROWSING_RE = re.compile(
    r"(?i)\b(apa sih|maksudnya|cara kerja\w*|itu apa|puisi|pantun|jadwal belajar|"
    r"cari makan|buka aplikasi|diskon|kalau .{0,40}jadi berapa)\b")
ABU_CHAT_RE = re.compile(
    r"(?i)\b(saat ini|sekarang|viral|trending|terakhir|postingan|terkini|"
    r"minggu ini|tadi malam|semalam)\b")

def router_llm(text, fallback):
    """Putuskan browsing/chat pakai few-shot; gagal/ngawur -> fallback regex."""
    contoh = "\n".join(f'Pesan: "{p}" -> {l}' for p, l in ROUTER_DEMO)
    prompt = ("Tentukan apakah pesan pengguna perlu browsing web (info terkini, "
              "isi link/repo/situs, harga/kurs/cuaca/skor/jadwal/berita saat ini) "
              "atau cukup chat (pengetahuan umum stabil, konsep, hitungan, "
              "terjemahan, karangan, idiom). Jawab satu kata persis: browsing "
              "atau chat.\n\n" + contoh + f'\nPesan: "{text[:300]}" ->')
    try:
        ans = apmix_chat([{"role": "user", "content": prompt}], 200)
        kata = re.findall(r"(?i)\b(browsing|chat)\b", ans or "")
        if kata:
            return kata[0].lower() == "browsing"
    except Exception as e:
        print("router llm gagal, fallback regex:", e, flush=True)
    return fallback

def perlu_agent_v2(text):
    """Regex dulu; LLM router hanya untuk zona abu-abu, hemat kuota."""
    t = (text or "").strip()
    if not t or t.startswith("/"):
        return False
    if URL_RE.search(t):
        return True
    dasar = bool(AGENT_KATA_RE.search(t))
    if dasar and ABU_BROWSING_RE.search(t):
        return router_llm(t, True)
    if not dasar and ABU_CHAT_RE.search(t):
        return router_llm(t, False)
    return dasar

def analisa_repo_langsung(chat_id, tugas):
    """Link repo GitHub + minta analisa: ambil API, jawab langsung tanpa loop JSON."""
    m = re.search(r"https?://\S*github\.com/\S+", tugas)
    if not m or not re.search(r"(?i)\b(analisa|analisis|jelaskan|review|ulas|apa ini|fungsi|layak)\b", tugas):
        return False
    info = github_repo_info(m.group(0))
    if not info:
        return False
    prompt = ("Analisa repo GitHub berikut hanya dari data di bawah, jangan mengarang di luar data. "
              "Jawab Bahasa Indonesia teks polos daftar nomor: 1. fungsi utama, 2. bahasa dan framework, "
              "3. struktur folder penting, 4. cara build dan menjalankan (bila tidak ada di data, bilang tidak disebut), "
              "5. fitur utama, 6. kekurangan atau risiko yang kelihatan, 7. kesimpulan layak dipakai atau tidak. "
              "Ringkas tapi jelas, jangan kirim kode mentah.\n\nPermintaan user: " + tugas[:500] + "\n\nData repo:\n" + info)
    ans = apmix_chat([{"role": "system", "content": SYS_DETAIL},
                      {"role": "user", "content": prompt}], 3000)
    if looks_raw(ans):
        ans = jelaskan_ulang(ans)
    hist = HIST.setdefault(chat_id, [])
    hist.append({"role": "user", "content": tugas})
    hist.append({"role": "assistant", "content": ans})
    del hist[:-12]
    send(chat_id, ans)
    return True

def jalankan_agent(chat_id, tugas):
    typing(chat_id)
    status_id = send_status(chat_id, "lagi kuambil halamannya\u2026")
    try:
        if analisa_repo_langsung(chat_id, tugas):
            return
    except Exception as e:
        print("analisa repo langsung gagal, lanjut agen:", e, flush=True)
    finally:
        delete_status(chat_id, status_id)
    status_id = send_status(chat_id, "lagi kuambil halamannya\u2026")
    try:
        hasil = run_agent(chat_id, tugas)
    finally:
        delete_status(chat_id, status_id)
    hist = HIST.setdefault(chat_id, [])
    hist.append({"role": "user", "content": tugas})
    hist.append({"role": "assistant", "content": hasil})
    del hist[:-12]
    send(chat_id, hasil)

def gen_image(chat_id, prompt):
    if not prompt:
        send(chat_id, "Format: /gambar deskripsi gambarnya")
        return
    typing(chat_id)
    q = urllib.parse.quote(prompt)
    last = None
    for model in ("turbo", "flux"):
        url = f"https://image.pollinations.ai/prompt/{q}?width=1024&height=1024&nologo=true&model={model}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                img = r.read()
                ctype = r.headers.get("Content-Type", "")
            if ctype.startswith("image/") and len(img) > 1000:
                send_photo(chat_id, img, prompt)
                return
            last = RuntimeError(f"respons bukan gambar ({ctype})")
        except urllib.error.HTTPError as e:
            last = RuntimeError(f"HTTP {e.code} (biasanya batas gratis 1 gambar/45 detik, tunggu sebentar)")
        except Exception as e:
            last = e
    send(chat_id, f"Gagal buat gambar: {last}")

def usage_text():
    req = urllib.request.Request("https://api.apmix.ai/v1/usage",
                                 headers={"Authorization": f"Bearer {APMIX_KEY}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        u = json.load(r)
    lines = [f"Plan: {u.get('plan', '?')}"]
    if u.get("allowance") is not None: lines.append(f"Kuota: {u['allowance']:,}")
    if u.get("used") is not None: lines.append(f"Terpakai: {u['used']:,}")
    if u.get("remaining") is not None: lines.append(f"Sisa token: {u['remaining']:,}")
    if u.get("topup_remaining") is not None: lines.append(f"Topup sisa: {u['topup_remaining']:,}")
    lines.append(f"Reset: {u.get('resets_at') or 'tidak ada'}")
    return "\n".join(lines)

# --- Analisa trading tanpa screenshot: data OHLCV gratis Yahoo Finance (tanpa key) ---
SIMBOL_YAHOO = {
    "xauusd": ("GC=F", "Emas (futures COMEX GC=F, proksi XAUUSD)"),
    "gold": ("GC=F", "Emas (futures COMEX GC=F, proksi XAUUSD)"),
    "emas": ("GC=F", "Emas (futures COMEX GC=F, proksi XAUUSD)"),
    "xagusd": ("SI=F", "Perak (futures SI=F)"),
    "btc": ("BTC-USD", "Bitcoin"), "bitcoin": ("BTC-USD", "Bitcoin"),
    "eth": ("ETH-USD", "Ethereum"), "ethereum": ("ETH-USD", "Ethereum"),
    "eurusd": ("EURUSD=X", "EUR/USD"), "gbpusd": ("GBPUSD=X", "GBP/USD"),
    "usdjpy": ("JPY=X", "USD/JPY"), "audusd": ("AUDUSD=X", "AUD/USD"),
    "usdcad": ("CAD=X", "USD/CAD"), "usdchf": ("CHF=X", "USD/CHF"),
    "nzdusd": ("NZDUSD=X", "NZD/USD"),
    "spx": ("^GSPC", "S&P 500"), "nasdaq": ("^IXIC", "Nasdaq"),
    "dow": ("^DJI", "Dow Jones"), "ihsg": ("^JKSE", "IHSG"),
    "oil": ("CL=F", "Minyak WTI (CL=F)"), "wti": ("CL=F", "Minyak WTI (CL=F)"),
    "brent": ("BZ=F", "Minyak Brent (BZ=F)"),
}

def _yahoo_ohlc(simbol, interval, rng):
    u = ("https://query1.finance.yahoo.com/v8/finance/chart/"
         + urllib.parse.quote(simbol, safe="") + f"?interval={interval}&range={rng}")
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as r:
        d = json.load(r)
    res = d["chart"]["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    bars = []
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        v = (q.get("volume") or [None] * len(ts))[i] or 0
        bars.append((t, float(o), float(h), float(l), float(c), float(v)))
    return bars

def _resample(bars, jam):
    out, cur = [], None
    for t, o, h, l, c, v in bars:
        bucket = t - (t % (jam * 3600))
        if cur and cur[0] == bucket:
            cur = (bucket, cur[1], max(cur[2], h), min(cur[3], l), c, cur[5] + v)
        else:
            if cur: out.append(cur)
            cur = (bucket, o, h, l, c, v)
    if cur: out.append(cur)
    return out

def _ema(vals, n):
    if len(vals) < n: return None
    k = 2 / (n + 1); e = sum(vals[:n]) / n
    for v in vals[n:]: e = v * k + e * (1 - k)
    return e

def _rsi(closes, n=14):
    if len(closes) <= n: return None
    gains = [max(closes[i] - closes[i-1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i-1] - closes[i], 0) for i in range(1, len(closes))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):
        ag = (ag * (n - 1) + g) / n; al = (al * (n - 1) + l) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)

def _atr(bars, n=14):
    if len(bars) <= n: return None
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i][2], bars[i][3], bars[i-1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / n
    for tr in trs[n:]: a = (a * (n - 1) + tr) / n
    return a

def _ringkas_tf(nama, bars):
    if len(bars) < 30:
        return f"{nama}: data kurang ({len(bars)} candle)"
    closes = [b[4] for b in bars]
    last = bars[-1]
    waktu = (datetime.fromtimestamp(last[0], timezone.utc) + timedelta(hours=8)).strftime("%d-%m %H:%M WITA")
    ema20, ema50, ema200 = _ema(closes, 20), _ema(closes, 50), _ema(closes, 200)
    rsi, atr = _rsi(closes), _atr(bars)
    ema12, ema26 = _ema(closes, 12), _ema(closes, 26)
    macd = (ema12 - ema26) if ema12 is not None and ema26 is not None else None
    # swing sederhana: high/low tertinggi-terendah 20 candle terakhir + sebelumnya
    hi20 = max(b[2] for b in bars[-20:]); lo20 = min(b[3] for b in bars[-20:])
    hi_prev = max(b[2] for b in bars[-40:-20]); lo_prev = min(b[3] for b in bars[-40:-20])
    struktur = ("HH/HL (naik)" if hi20 > hi_prev and lo20 > lo_prev else
                "LH/LL (turun)" if hi20 < hi_prev and lo20 < lo_prev else "campuran/range")
    def f(x, d=2): return f"{x:.{d}f}" if x is not None else "-"
    return (f"{nama} ({len(bars)} candle, candle terakhir {waktu}): close {f(last[4])}, "
            f"struktur {struktur}, high20 {f(hi20)}, low20 {f(lo20)}, "
            f"EMA20 {f(ema20)}, EMA50 {f(ema50)}, EMA200 {f(ema200)}, "
            f"RSI14 {f(rsi, 1)}, MACD {f(macd, 3)}, ATR14 {f(atr)}")

def analisa_chart(chat_id, kata):
    kunci = re.sub(r"[^a-z0-9]", "", (kata or "").lower())
    simbol, label = SIMBOL_YAHOO.get(kunci, (None, None))
    if not simbol:
        # coba sebagai ticker saham langsung, mis. AAPL, BBCA.JK
        kandidat = (kata or "").strip().upper()
        if re.fullmatch(r"[A-Z0-9.^=-]{1,12}", kandidat):
            simbol, label = kandidat, kandidat
        else:
            return ("Simbol tidak dikenal. Contoh: analisa xauusd, analisa btc, analisa eurusd, "
                    "analisa ihsg, atau ticker saham mis. analisa AAPL.")
    m15 = _yahoo_ohlc(simbol, "15m", "1mo")
    h1 = _yahoo_ohlc(simbol, "60m", "1mo")
    d1 = _yahoo_ohlc(simbol, "1d", "1y")
    if not h1 and not d1:
        return f"Data {label} tidak tersedia dari Yahoo Finance saat ini."
    h4 = _resample(h1, 4) if h1 else []
    ringkasan = "\n".join(x for x in [
        _ringkas_tf("D1", d1), _ringkas_tf("H4", h4),
        _ringkas_tf("H1", h1), _ringkas_tf("M15", m15)] if x)
    terbaru = max([b[-1][0] for b in (m15, h1, d1) if b], default=0)
    umur_jam = (time.time() - terbaru) / 3600 if terbaru else 999
    jam_data = (datetime.fromtimestamp(terbaru, timezone.utc) + timedelta(hours=8)).strftime("%d-%m-%Y %H:%M WITA")
    basi = " DATA BASI/pasar tutup: candle terakhir sudah lama, jangan dipakai entry." if umur_jam > 6 else ""
    prompt = (f"Analisa multi-timeframe {label} dari data OHLCV asli di bawah (sumber Yahoo Finance, "
              f"data terakhir {jam_data}).{basi}\n{ringkasan}\n"
              "Pakai Direction (D1/H4) -> Location (H1 support/resistance) -> Execution (M15 timing). "
              "Sebut sumber dan jam data di awal. Urutkan: 1) bias TF besar, 2) support/resistance dari angka di atas, "
              "3) indikator (EMA/RSI/MACD/ATR) sesuai angka, jangan mengarang, 4) skenario utama dan lawan: "
              "area entry, invalidasi/stop, target, RR, 5) status valid/watch/no-trade (RR di bawah 1:2 atau data basi = no-trade). "
              "Akhiri catatan bukan saran finansial.")
    msgs = [{"role": "system", "content": sys_prompt(chat_id, "chart trading xauusd")},
            {"role": "user", "content": prompt}]
    return chat_router(chat_id, msgs, max(max_tok(chat_id), 2000))

ANALISA_RE = re.compile(r"(?i)^(?:analisa|analisis|analyze|cek|lihat)\s+(?:chart\s+|harga\s+)?"
                        r"([a-zA-Z0-9.^=-]{2,12})(?:\s+(?:m15|h1|h4|d1|multi))?\s*$")


def handle(chat_id, uid, msg):
    text = (msg.get("text") or "").strip()
    photo = msg.get("photo") or []
    doc = msg.get("document") or {}
    caption = (msg.get("caption") or "").strip()
    if photo and re.match(r"(?i)^(edit|ubah|jadikan|ganti)\b", caption):
        send(chat_id, "Edit foto pakai AI belum bisa: model edit gambar Pollinations butuh API key berbayar. Foto ini bisa kuanalisa, atau buat gambar baru pakai /gambar.")
        return
    if photo:
        typing(chat_id)
        try:
            send(chat_id, ask_ai_image(chat_id, photo[-1]["file_id"], caption))
        except Exception as e:
            send(chat_id, f"Error AI gambar: {e}")
        return
    if doc:
        name = (doc.get("file_name") or "").lower()
        mime = doc.get("mime_type") or ""
        if mime.startswith("image/"):
            typing(chat_id)
            try:
                send(chat_id, ask_ai_image(chat_id, doc["file_id"], caption))
            except Exception as e:
                send(chat_id, f"Error AI gambar: {e}")
            return
        if name.endswith((".txt", ".md", ".json", ".csv", ".log", ".py", ".js")) or mime.startswith("text/"):
            typing(chat_id)
            try:
                _, data = tg_file_bytes(doc["file_id"], limit=200_000)
                isi = data.decode("utf-8", "ignore")[:12000]
                prompt = caption or "Ringkas dan jelaskan isi file ini singkat dalam Bahasa Indonesia."
                send(chat_id, ask_ai(chat_id, f"{prompt}\n\n--- isi {name} ---\n{isi}"))
            except Exception as e:
                send(chat_id, f"Error baca file: {e}")
            return
        send(chat_id, "File itu belum bisa kubaca. Kirim foto, atau file teks (.txt/.md/.json/.csv/.log).")
        return
    if not text:
        if msg.get("voice") or msg.get("audio") or msg.get("video") or msg.get("video_note"):
            send(chat_id, "Pesan suara/video belum bisa kudengar. Kirim teks, foto, atau file teks saja.")
        return
    # konteks reply
    reply = msg.get("reply_to_message") or {}
    rtext = (reply.get("text") or reply.get("caption") or "").strip()
    mgh = re.match(r"(?i)^(?:cari|carikan|search)\b.*?\bgithub\b\s*(?:atau\s+manapun\s+)?(?:repo\s+)?(.+)$", text)
    if not mgh:
        mgh = re.match(r"(?i)^(?:cari|carikan|search)\s+(?:repo\s+)?(.+?)\s+di\s+github\b.*$", text)
    if mgh:
        typing(chat_id)
        try: send(chat_id, github_cari(mgh.group(1).strip()))
        except Exception as e: send(chat_id, f"Error GitHub: {e}")
        return
    mnet = re.match(r"(?i)^(?:cari|carikan|search|riset)\s+(?:di\s+)?(?:internet|web|google)\s+(.+)$", text)
    if mnet:
        text = "/riset " + mnet.group(1).strip()
    mtxt = re.match(r"(?i)^(buat|buatkan|bikin|kirim|kirimkan)\s+(file\s+)?(txt|teks|pdf|csv|md|markdown|json|html|docx|word|xlsx|excel)\s*(berisi|tentang|isinya)?\s*(.+)$", text)
    if mtxt:
        typing(chat_id)
        try:
            ext = {"teks":"txt","markdown":"md","word":"docx","excel":"xlsx"}.get(mtxt.group(3).lower(), mtxt.group(3).lower())
            kirim_file_ai(chat_id, ext, mtxt.group(5).strip())
        except Exception as e:
            send(chat_id, f"Error buat file: {e}")
        return
    m = re.match(r"(?i)^(buat|buatkan|bikin|bikinkan|generate|gambar|lukis|draw)\s+(gambar|foto|ilustrasi|image)?\s*(.+)$", text)
    if m and (m.group(2) or m.group(1).lower() in ("gambar", "lukis", "draw")):
        gen_image(chat_id, m.group(3).strip())
        return
    cmd, _, arg = text.partition(" ")
    cmd = cmd.lower().split("@")[0]
    arg = arg.strip()
    if cmd == "/start":
        send(chat_id, "Halo, kirim pertanyaan apa saja.\n\n" + HELP)
    elif cmd in ("/help", "/menu"):
        send(chat_id, HELP)
    elif cmd == "/reset":
        HIST.pop(chat_id, None)
        send(chat_id, "Ingatan chat dihapus.")
    elif cmd == "/singkat":
        MODE[chat_id] = "singkat"
        send(chat_id, "Mode singkat/hemat token aktif.")
    elif cmd == "/detail":
        MODE[chat_id] = "detail"
        send(chat_id, "Mode detail aktif, jawaban lebih lengkap (token lebih boros).")
    elif cmd == "/gambar":
        gen_image(chat_id, arg)
    elif cmd == "/txt":
        if not arg and not rtext:
            send(chat_id, "Format: /txt isi teksnya")
        else:
            send_document(chat_id, "zoara.txt", (arg or rtext).encode(), "File txt dari Zoara")
    elif cmd == "/txtai":
        if not arg:
            send(chat_id, "Format: /txtai perintah buat AI")
        else:
            typing(chat_id)
            try:
                isi = ask_ai(chat_id, arg)
                send_document(chat_id, "zoara.txt", isi.encode(), "File txt dari Zoara")
            except Exception as e:
                send(chat_id, f"Error buat file txt: {e}")
    elif cmd.lstrip("/") in FILE_TYPES:
        ext = cmd.lstrip("/")
        if not arg and not rtext:
            send(chat_id, f"Format: /{ext} perintah buat AI")
        else:
            try:
                kirim_file_ai(chat_id, ext, arg or rtext)
            except Exception as e:
                send(chat_id, f"Error buat file {ext}: {e}")
    elif cmd in ("/artikel", "/lagu"):
        if not arg:
            send(chat_id, f"Format: {cmd} topiknya")
        else:
            typing(chat_id)
            old=MODE.get(chat_id); MODE[chat_id]="detail"
            try:
                if cmd=="/artikel":
                    prompt=f"Tulis artikel Bahasa Indonesia yang rapi dan lengkap tentang: {arg}. Pakai judul, subjudul, dan penutup."
                else:
                    prompt=f"Buatkan lirik lagu Bahasa Indonesia tentang: {arg}. Sertakan judul, bait, reff, dan saran chord sederhana. Catatan: ini lirik saja, bukan audio."
                send(chat_id, ask_ai(chat_id, prompt))
            except Exception as e:
                send(chat_id, f"Error AI: {e}")
            finally:
                if old: MODE[chat_id]=old
                else: MODE.pop(chat_id,None)
    elif cmd in ("/riset", "/research", "/cari"):
        if not arg:
            send(chat_id, "Format: /riset topiknya")
        else:
            typing(chat_id)
            try:
                items, konteks = web_riset(arg)
                if not items:
                    send(chat_id, "Tidak ketemu hasil web untuk topik itu.")
                else:
                    old=MODE.get(chat_id); MODE[chat_id]="detail"
                    try:
                        ans=ask_ai(chat_id, "Riset topik berikut dari sumber web di bawah. Jawab Bahasa Indonesia, sebutkan fakta pentingnya, dan cantumkan URL sumbernya. Jangan mengarang di luar sumber.\n\nTopik: "+arg+"\n\n"+konteks)
                    finally:
                        if old: MODE[chat_id]=old
                        else: MODE.pop(chat_id,None)
                    send(chat_id, ans)
            except Exception as e:
                send(chat_id, f"Error riset: {e}")
    elif cmd == "/github":
        if not arg: send(chat_id, "Format: /github kata kunci")
        else:
            typing(chat_id)
            try: send(chat_id, github_cari(arg))
            except Exception as e: send(chat_id, f"Error GitHub: {e}")
    elif cmd in ("/buka", "/url"):
        if not arg: send(chat_id, "Format: /buka https://contoh.com")
        else:
            typing(chat_id)
            try:
                isi=buka_url(arg.split()[0])
                send(chat_id, ask_ai(chat_id, "Ringkas isi halaman web berikut dalam Bahasa Indonesia, sebutkan poin pentingnya:\n\n"+isi))
            except Exception as e: send(chat_id, f"Error buka URL: {e}")
    elif cmd in ("/gratis", "/gratisan", "/promo"):
        typing(chat_id)
        fokus = f" Fokus khusus: {arg}." if arg else ""
        tugas = ("Cari hal-hal GRATIS terbaru di internet mencakup SEMUA kategori: kredit/token AI gratis, "
                 "VPS/server/hosting gratis, domain gratis, VPN gratis, storage gratis, API gratis, "
                 "software/game gratis, kursus/ebook gratis, airdrop, dan promo/kupon gratis. "
                 "Cari SATU kategori per pencarian dengan query Inggris spesifik, contoh: free AI API credits 2026, free VPS no credit card, free domain, free VPN, free cloud storage, free API no signup, free games this week, free online courses certificate, crypto airdrop free. Buka sumber resminya untuk verifikasi, "
                 "buang yang sudah kedaluwarsa atau butuh kartu kredit. "
                 "Lalu buat file txt berisi daftar per kategori: nama, yang didapat, syarat, batas waktu, link resmi. "
                 "Jangan mengarang, hanya yang terbukti dari sumber." + fokus)
        try: jalankan_agent(chat_id, tugas)
        except Exception as e: send(chat_id, f"Error gratisan: {e}")
    elif cmd in ("/agent", "/agen"):
        if not arg: send(chat_id, "Format: /agent tugasnya, contoh: /agent cari di github bot telegram lalu buat file txt daftarnya")
        else:
            try: jalankan_agent(chat_id, arg)
            except Exception as e: send(chat_id, f"Error agen: {e}")
    elif cmd == "/ringkas":
        if not arg and not rtext:
            send(chat_id, "Format: /ringkas teksnya, atau reply pesan lalu /ringkas")
        else:
            typing(chat_id)
            try:
                send(chat_id, ask_ai(chat_id, "Ringkas teks berikut sangat singkat dalam Bahasa Indonesia:\n\n" + (arg or rtext)))
            except Exception as e:
                send(chat_id, f"Error AI: {e}")
    elif cmd == "/terjemah":
        if not arg and not rtext:
            send(chat_id, "Format: /terjemah teksnya, atau reply pesan lalu /terjemah")
        else:
            typing(chat_id)
            try:
                send(chat_id, ask_ai(chat_id, "Terjemahkan teks berikut: bila Bahasa Indonesia ke Inggris, bila bahasa lain ke Bahasa Indonesia. Keluarkan hasil terjemahannya saja:\n\n" + (arg or rtext)))
            except Exception as e:
                send(chat_id, f"Error AI: {e}")
    elif cmd == "/model":
        pilih = (arg or "").strip().lower()
        if pilih in MODEL_PILIHAN:
            PILIHAN_CHAT[chat_id] = pilih
            send(chat_id, f"Model chat diganti ke {pilih} ({MODEL_PILIHAN[pilih][1]}).")
        elif pilih:
            send(chat_id, "Pilihan tidak dikenal. Pakai: /model kilo, /model deepseek, atau /model hy4")
        else:
            aktif = model_aktif(chat_id)
            send(chat_id, f"Model aktif: {aktif} ({MODEL_PILIHAN[aktif][1]})\n"
                          "Ganti: /model kilo | /model deepseek | /model hy4")
    elif cmd == "/models":
        try:
            req = urllib.request.Request("https://api.apmix.ai/v1/models",
                                         headers={"Authorization": f"Bearer {APMIX_KEY}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            ids = [m.get("id", "?") for m in data.get("data", [])]
            send(chat_id, "Model tersedia:\n" + "\n".join(ids[:60]))
        except Exception as e:
            send(chat_id, f"Error models: {e}")
    elif cmd in ("/token", "/usage", "/kuota"):
        try:
            send(chat_id, usage_text())
        except Exception as e:
            send(chat_id, f"Error token: {e}")
    elif cmd == "/ping":
        send(chat_id, "Pong, bot hidup v25.")
    elif cmd == "/id":
        send(chat_id, f"ID Telegram kamu: {uid}\nID chat: {chat_id}")
    elif cmd == "/status":
        up = str(timedelta(seconds=int(time.time() - START)))
        wita = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%d-%m-%Y %H:%M WITA")
        try:
            tok = usage_text()
        except Exception as e:
            tok = f"token: error {e}"
        send(chat_id, f"Bot hidup v25\nUptime: {up}\nWaktu: {wita}\nModel: {model_aktif(chat_id)} ({MODEL_PILIHAN[model_aktif(chat_id)][1]})\nMode: {MODE.get(chat_id, 'singkat')}\n{tok}")
    elif cmd.startswith("/"):
        send(chat_id, "Perintah tidak dikenal.\n\n" + HELP)
    elif cmd in ("/analisa", "/analisis", "/chart"):
        typing(chat_id)
        try:
            send(chat_id, analisa_chart(chat_id, arg.split()[0] if arg else "xauusd"))
        except Exception as e:
            send(chat_id, f"Error analisa: {e}")
    else:
        full = f"(konteks pesan sebelumnya: {rtext})\n{text}" if rtext else text
        m_analisa = ANALISA_RE.match(text)
        if m_analisa and re.sub(r"[^a-z0-9]", "", m_analisa.group(1).lower()) in SIMBOL_YAHOO:
            typing(chat_id)
            try:
                send(chat_id, analisa_chart(chat_id, m_analisa.group(1)))
            except Exception as e:
                send(chat_id, f"Error analisa: {e}")
            return
        auto = perlu_agent_v2(text) or (
            bool(rtext and URL_RE.search(rtext))
            and bool(re.search(r"(?i)\b(ringkas|jelaskan|isi|apa)\b", text)))
        if auto:
            # Auto-agent: chat biasa berisi link/github/cari/buka langsung browsing.
            tugas = (full + "\n\n(Wajib pakai alat browsing web_search/buka_url/github dulu "
                     "sebelum final; jangan jawab dari ingatan. Kalau gagal ambil halaman, "
                     "bilang gagal jujur, jangan mengarang.)")
            try:
                jalankan_agent(chat_id, tugas)
            except Exception as e:
                send(chat_id, f"Gagal ambil halaman/hasil web: {e}")
        else:
            typing(chat_id)
            try:
                send(chat_id, ask_ai(chat_id, full))
            except Exception as e:
                send(chat_id, f"Error AI: {e}")

def bot_loop():
    load_owner()
    try:
        tg("setMyCommands", {"commands": [
            {"command": "help", "description": "Daftar perintah"},
            {"command": "token", "description": "Sisa token Apmix"},
            {"command": "gambar", "description": "Buat gambar AI gratis"},
            {"command": "ringkas", "description": "Ringkas teks"},
            {"command": "terjemah", "description": "Terjemahkan teks"},
            {"command": "singkat", "description": "Mode hemat token"},
            {"command": "detail", "description": "Mode jawaban lengkap"},
            {"command": "status", "description": "Status bot"},
            {"command": "reset", "description": "Hapus ingatan chat"},
        ]}, timeout=20)
    except Exception as e:
        print("setMyCommands gagal", e, flush=True)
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
                if not chat_id or uid is None:
                    continue
                STATE["last"] = datetime.now(timezone.utc).isoformat()
                if STATE["owner"] is None:
                    save_owner(uid)
                    send(chat_id, "Bot AI aktif. Kamu pemilik bot ini.\n\n" + HELP)
                    continue
                if uid != STATE["owner"]:
                    send(chat_id, "Bot ini pribadi.")
                    continue
                handle(chat_id, uid, msg)
        except Exception as e:
            print("poll error", e, flush=True)
            time.sleep(5)

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        missing = [n for n, v in [("TELEGRAM_BOT_TOKEN", TG_TOKEN), ("APMIX_API_KEY", APMIX_KEY)] if not v]
        body = (f"bot telegram ai v25 {'siap' if STATE['ready'] else 'menunggu ' + ' dan '.join(missing) + ' di .env'} "
                f"{datetime.now(timezone.utc).isoformat()}").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    print(f"tes-ringan start port={PORT} ready={STATE['ready']}", flush=True)
    if STATE["ready"]:
        threading.Thread(target=bot_loop, daemon=True).start()
    HTTPServer(("0.0.0.0", PORT), H).serve_forever()
