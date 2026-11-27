# NEXA VIDEO HOST: Vercel serverless Telegram webhook bot
import os, json, time, logging, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler

BOT_TOKEN      = os.getenv("BOT_TOKEN", "9090596625:AAFyN4pGoLcMcEAoCXkdxYqQQD9yE2xz1ZQ")
BOT_USERNAME   = os.getenv("BOT_USERNAME", "FX_VIDEO322_BOT").lstrip("@")
CHANNEL_ID     = str(os.getenv("CHANNEL_ID", "-1004308342058"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
DB_URL         = os.getenv("FIREBASE_DATABASE_URL",
                  "https://bota-1aaba-default-rtdb.firebaseio.com").rstrip("/")
SERVICE_ACCOUNT = os.getenv("FIREBASE_SERVICE_ACCOUNT", "")

logging.basicConfig(level=logging.INFO)

FIREBASE_CONFIG = {
 "apiKey": os.getenv("FB_API_KEY", "AIzaSyBHqzG7JuC3cPhKXBpBJ4PcRRU_mkGhoio"),
 "authDomain": "bota-1aaba.firebaseapp.com",
 "databaseURL": DB_URL,
 "projectId": "bota-1aaba",
 "storageBucket": "bota-1aaba.firebasestorage.app",
 "messagingSenderId": "928998515135",
 "appId": "1:928998515135:web:fd1dcae7ffdb6e5c75410a"
}

def now():
    return int(time.time() * 1000)

def firebase_token():
    if not SERVICE_ACCOUNT:
        raise RuntimeError("FIREBASE_SERVICE_ACCOUNT missing")
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    creds = service_account.Credentials.from_service_account_info(
        json.loads(SERVICE_ACCOUNT),
        scopes=[
            "https://www.googleapis.com/auth/firebase.database",
            "https://www.googleapis.com/auth/userinfo.email",
        ],
    )
    creds.refresh(Request())
    return creds.token

def db(method, path, value=None):
    url = DB_URL + "/" + path.strip("/") + ".json?access_token=" + urllib.parse.quote(firebase_token())
    data = None if value is None else json.dumps(value).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=18) as r:
        raw = r.read()
        return json.loads(raw.decode()) if raw else None

def tg(method, data=None):
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN missing")
    req = urllib.request.Request(
        "https://api.telegram.org/bot" + BOT_TOKEN + "/" + method,
        data=json.dumps(data or {}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=35) as r:
        result = json.loads(r.read().decode())
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))
    return result.get("result")

def inc(path):
    db("PUT", path, int(db("GET", path) or 0) + 1)

def save_video(post):
    chat_id = str(post.get("chat", {}).get("id", ""))
    if chat_id != CHANNEL_ID:
        logging.warning("Ignoring channel post from chat_id=%s (expected %s)", chat_id, CHANNEL_ID)
        return
    media = post.get("video")
    if not media:
        doc = post.get("document") or {}
        mime = str(doc.get("mime_type", "")).lower()
        if mime.startswith("video/"):
            media = doc
    if not media:
        return
    vid = str(post["message_id"])
    old = db("GET", "videos/" + vid)
    caption = post.get("caption", "")
    title = caption.splitlines()[0][:100] if caption else media.get("file_name", "Untitled video")
    share_link = "https://t.me/" + BOT_USERNAME + "?start=" + vid
    item = {
        "video_id": vid, "title": title, "caption": caption,
        "file_id": media["file_id"], "file_unique_id": media.get("file_unique_id", ""),
        "channel_id": CHANNEL_ID, "message_id": post["message_id"],
        "file_size": media.get("file_size", 0),
        "duration": post.get("video", {}).get("duration", 0),
        "views": old.get("views", 0) if old else 0,
        "share_token": vid, "share_link": share_link,
        "status": "active",
        "created_at": old.get("created_at", now()) if old else now(),
    }
    db("PUT", "videos/" + vid, item)
    if not old:
        inc("statistics/total_videos")
        try:
            tg("sendMessage", {
                "chat_id": CHANNEL_ID,
                "reply_to_message_id": post["message_id"],
                "allow_sending_without_reply": True,
                "text": "✅ ভিডিও লিংক তৈরি হয়েছে:\n" + share_link,
            })
        except Exception:
            logging.exception("Failed to post share link")
    else:
        logging.info("Updated existing video record %s", vid)

def save_user_message(m):
    if m.get("chat", {}).get("type") != "private":
        return
    u = m.get("from", {})
    uid = str(u.get("id", ""))
    if not uid:
        return
    old = db("GET", "users/" + uid)
    profile = {
        "telegram_user_id": uid,
        "first_name": u.get("first_name", ""),
        "username": u.get("username", ""),
        "last_seen": now(),
        "status": "active",
    }
    if not old:
        profile.update({"joined_at": now(), "total_views": 0})
        inc("statistics/total_users")
    db("PATCH", "users/" + uid, profile)

    text = m.get("text", "")
    if not text.startswith("/start"):
        return
    parts = text.split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""
    if not payload:
        tg("sendMessage", {"chat_id": uid,
            "text": "স্বাগতম! ভিডিও লিংক থেকে Start চাপলেই ভিডিও পাবেন।"})
        return
    v = db("GET", "videos/" + payload)
    if not v or v.get("status") != "active" or not v.get("file_id"):
        tg("sendMessage", {"chat_id": uid,
            "text": "দুঃখিত, ভিডিওটি পাওয়া যায়নি অথবা সরানো হয়েছে।"})
        return
    tg("sendVideo", {"chat_id": uid, "video": v["file_id"],
                     "caption": (v.get("caption") or v.get("title", ""))[:1024]})
    db("PATCH", "videos/" + payload, {"views": int(v.get("views", 0)) + 1})
    db("PATCH", "users/" + uid, {
        "total_views": int(db("GET", "users/" + uid + "/total_views") or 0) + 1})
    inc("statistics/total_views")

def process(update):
    if "channel_post" in update:
        save_video(update["channel_post"])
    elif "edited_channel_post" in update:
        save_video(update["edited_channel_post"])
    elif "message" in update:
        save_user_message(update["message"])

# ---------- Dashboard HTML (আগের মতোই, সংক্ষেপে) ----------
HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NEXA VIDEO HOST — Admin</title>
<style>
body{margin:0;background:#080c16;color:#eff5ff;font:14px Arial,sans-serif;padding:22px}
.wrap{max-width:1200px;margin:auto}.brand{font-weight:800;letter-spacing:2px}.brand span{color:#35c9e7}
.card{background:#17243a;border:1px solid #2b3a52;border-radius:14px;padding:18px;margin:16px 0}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
input{background:#0a1220;border:1px solid #2b3a52;padding:12px;border-radius:8px;color:#fff;width:100%;margin:6px 0}
button{background:linear-gradient(110deg,#8061ff,#249ec7);border:0;color:#fff;padding:11px 15px;border-radius:8px;font-weight:700;cursor:pointer}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:10px;border-bottom:1px solid #2b3a52}
#app{display:none}.error{color:#ff9292}
</style></head><body><main class="wrap">
<div id="login" class="card" style="max-width:420px;margin:10vh auto">
 <div class="brand">NEXA <span>ADMIN</span></div><h2>Welcome back</h2>
 <form id="loginForm"><input id="email" type="email" placeholder="Admin email" required>
 <input id="password" type="password" placeholder="Password" required>
 <button id="signin" type="submit">Sign in</button></form>
 <p id="err" class="error"></p>
 <p style="font-size:12px;color:#93a4bd">Firebase Authentication অ্যাকাউন্ট দিয়ে সাইন ইন করুন, এবং Realtime Database → admins → UID → true সেট করুন।</p>
</div>
<div id="app">
 <h1>Dashboard</h1><button id="logout">Sign out</button>
 <div class="grid">
  <div class="card"><small>Total videos</small><strong id="tv">0</strong></div>
  <div class="card"><small>Total users</small><strong id="tu">0</strong></div>
  <div class="card"><small>Total views</small><strong id="tw">0</strong></div>
 </div>
 <div class="card"><h2>Videos</h2><input id="search" placeholder="Search">
 <table><thead><tr><th>Title</th><th>Views</th><th>Status</th></tr></thead><tbody id="videos"></tbody></table></div>
 <div class="card"><h2>Users</h2><div id="users"></div></div>
</div></main>
<script src="https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.14.1/firebase-auth-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.14.1/firebase-database-compat.js"></script>
<script>
(function(){
 const cfg=__CFG__; const $=id=>document.getElementById(id);
 let app,auth,database,videos={},started=false;
 try{app=firebase.initializeApp(cfg);auth=firebase.auth();database=firebase.database();}
 catch(e){$("err").textContent=e.message;return;}
 $("loginForm").addEventListener("submit",async ev=>{
  ev.preventDefault();$("err").textContent="";
  try{await auth.signInWithEmailAndPassword($("email").value.trim(),$("password").value);}
  catch(e){$("err").textContent=e.message;}
 });
 $("logout").addEventListener("click",()=>auth.signOut());
 auth.onAuthStateChanged(async user=>{
  if(!user){$("login").style.display="block";$("app").style.display="none";return;}
  const snap=await database.ref("admins/"+user.uid).once("value");
  if(snap.val()!==true){await auth.signOut();$("err").textContent="Admin নয়: admins/"+user.uid+" = true";return;}
  $("login").style.display="none";$("app").style.display="block";
  if(started)return;started=true;
  database.ref("statistics").on("value",s=>{const v=s.val()||{};
    $("tv").textContent=v.total_videos||0;$("tu").textContent=v.total_users||0;$("tw").textContent=v.total_views||0;});
  database.ref("videos").on("value",s=>{videos=s.val()||{};render();});
  database.ref("users").on("value",s=>{
    const list=Object.values(s.val()||{}).sort((a,b)=>(b.last_seen||0)-(a.last_seen||0)).slice(0,25);
    $("users").innerHTML=list.map(u=>"<div><b>"+safe(u.first_name||"User")+"</b> @"+safe(u.username||"—")+"</div>").join("")||"No users";});
 });
 function safe(v){return String(v).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
 function render(){
  const q=$("search").value.toLowerCase();
  $("videos").innerHTML=Object.entries(videos).filter(([id,v])=>(v.title||"").toLowerCase().includes(q)||id.includes(q))
   .map(([id,v])=>"<tr><td>"+safe(v.title||"Untitled")+"</td><td>"+(v.views||0)+"</td><td>"+safe(v.status||"active")+"</td></tr>").join("")
   ||"<tr><td colspan='3'>No videos</td></tr>";
 }
 $("search").addEventListener("input",render);
})();
</script></body></html>""".replace("__CFG__", json.dumps(FIREBASE_CONFIG))

# ---------- Vercel Handler ----------
class handler(BaseHTTPRequestHandler):
    def _send(self, status, body, ctype="text/plain; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/api", "/api/", "/admin"):
            return self._send(200, HTML, "text/html; charset=utf-8")
        if path == "/api/health" or path == "/health":
            return self._send(200, json.dumps({"ok": True, "bot": BOT_USERNAME}), "application/json")
        return self._send(404, "Not found")

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path not in ("/api", "/api/", "/"):
            return self._send(404, "Not found")
        try:
            length = int(self.headers.get("content-length", 0) or 0)
            raw = self.rfile.read(length) if length else b"{}"
            update = json.loads(raw.decode("utf-8"))
        except Exception as e:
            logging.exception("Invalid webhook payload")
            return self._send(400, "Bad request")
        # নিরাপত্তা: WEBHOOK_SECRET সেট করা থাকলে যাচাই করুন
        if WEBHOOK_SECRET:
            got = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if got != WEBHOOK_SECRET:
                return self._send(403, "Forbidden")
        try:
            process(update)
        except Exception:
            logging.exception("Update processing failed")
        # Telegram কে সবসময় 200 ফেরত দিন, নাহলে রিট্রাই করবে
        return self._send(200, "OK")
