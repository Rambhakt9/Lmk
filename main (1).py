"""Local Market backend. Run: uvicorn main:app --host 0.0.0.0 --port $PORT"""
import os, time, sqlite3, secrets, hashlib, math
from contextlib import closing
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Header, UploadFile, Form, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR", os.path.join(HERE, "data"))
os.makedirs(DATA + "/uploads", exist_ok=True)
DB = DATA + "/market.db"
PLAN_DAYS = {"m": 30, "h": 182, "y": 365, "l": 0}  # Rs 99 / 499 / 999 / 5999
AD_DAYS, AD_PRICE = 7, 49

def now(): return int(time.time() * 1000)

def run(sql, *a):
    with closing(sqlite3.connect(DB)) as c:
        c.row_factory = sqlite3.Row
        cur = c.execute(sql, a); c.commit()
        return [dict(r) for r in cur.fetchall()] if cur.description else cur.lastrowid

run("""create table if not exists users(id integer primary key, phone text unique, pw text, salt text, role text, token text)""")
run("""create table if not exists shops(owner integer primary key, name text, address text, lat real, lng real, plan text, until integer)""")
run("""create table if not exists products(id integer primary key, shop integer, name text, price real, cat text, info text, img text, avail integer, ad integer, t integer)""")
run("""create table if not exists events(pid integer, uid integer, shop integer, v integer, i integer, primary key(pid, uid))""")
run("""create table if not exists reviews(shop integer, uid integer, stars integer, text text, name text, t integer, primary key(shop, uid))""")
run("""create table if not exists history(uid integer, q text, t integer)""")

app = FastAPI(title="Local Market")

def hp(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100_000).hex()
def live(s): return bool(s) and (s["plan"] == "l" or s["until"] > now())
def km(a, b, c, d):
    r = math.radians
    x = math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))

def user(authorization: str = Header("")):
    t = authorization.replace("Bearer ", "")
    r = run("select * from users where token=?", t) if t else []
    if not r: raise HTTPException(401, "Please log in again")
    return r[0]
def seller(u=Depends(user)):
    if u["role"] != "s": raise HTTPException(403, "Shop owners only")
    return u
def buyer(u=Depends(user)):  # sellers can never browse other shops or prices
    if u["role"] != "b": raise HTTPException(403, "Buyers only")
    return u

class Auth(BaseModel): phone: str; password: str; role: str = "b"
class ShopIn(BaseModel): name: str; address: str; lat: float; lng: float
class PlanIn(BaseModel): plan: str
class ReviewIn(BaseModel): stars: int; text: str; name: str = ""

@app.post("/api/register")
def register(a: Auth):
    if a.role not in ("s", "b"): raise HTTPException(400, "Bad role")
    if len(a.phone) < 10 or len(a.password) < 6: raise HTTPException(400, "Enter a valid mobile number and a password of 6+ characters")
    if run("select 1 from users where phone=?", a.phone): raise HTTPException(400, "This number is already registered. Please log in.")
    salt, tok = secrets.token_hex(8), secrets.token_hex(24)
    run("insert into users(phone,pw,salt,role,token) values(?,?,?,?,?)", a.phone, hp(a.password, salt), salt, a.role, tok)
    return {"token": tok, "role": a.role}

@app.post("/api/login")
def login(a: Auth):
    r = run("select * from users where phone=?", a.phone)
    if not r or hp(a.password, r[0]["salt"]) != r[0]["pw"]: raise HTTPException(400, "Wrong number or password")
    tok = secrets.token_hex(24); run("update users set token=? where id=?", tok, r[0]["id"])
    return {"token": tok, "role": r[0]["role"]}

@app.get("/api/me")
def me(u=Depends(user)):
    s = run("select * from shops where owner=?", u["id"])
    return {"role": u["role"], "shop": s[0] if s else None, "active": live(s[0] if s else None)}

@app.post("/api/shop")
def shop_save(s: ShopIn, u=Depends(seller)):
    if run("select 1 from shops where owner=?", u["id"]):
        run("update shops set name=?,address=?,lat=?,lng=? where owner=?", s.name, s.address, s.lat, s.lng, u["id"])
    else:
        run("insert into shops values(?,?,?,?,?,'',0)", u["id"], s.name, s.address, s.lat, s.lng)
    return {"ok": True}

@app.post("/api/plan")
def plan(p: PlanIn, u=Depends(seller)):  # checkout is simulated: connect Razorpay here
    if p.plan not in PLAN_DAYS: raise HTTPException(400, "Unknown plan")
    s = run("select * from shops where owner=?", u["id"])
    if not s: raise HTTPException(400, "Register your shop first")
    base = max(now(), s[0]["until"])
    run("update shops set plan=?, until=? where owner=?", p.plan, 0 if p.plan == "l" else base + PLAN_DAYS[p.plan] * 86400000, u["id"])
    return {"ok": True}

@app.get("/api/my/products")
def my_products(u=Depends(seller)):
    ps = run("select * from products where shop=? order by t desc", u["id"])
    for p in ps:
        p["views"] = run("select count(*) n from events where pid=? and v=1", p["id"])[0]["n"]
        p["interested"] = run("select count(*) n from events where pid=? and i=1", p["id"])[0]["n"]
    return ps

@app.post("/api/products")
async def add_product(name: str = Form(...), price: float = Form(...), cat: str = Form(...), info: str = Form(""),
                      photo: UploadFile = File(...), u=Depends(seller)):
    if not run("select 1 from shops where owner=?", u["id"]): raise HTTPException(400, "Register your shop first")
    data = await photo.read()
    if len(data) > 3_000_000 or price <= 0: raise HTTPException(400, "Photo too large or invalid price")
    fn = secrets.token_hex(8) + ".jpg"
    with open(f"{DATA}/uploads/{fn}", "wb") as f: f.write(data)
    run("insert into products(shop,name,price,cat,info,img,avail,ad,t) values(?,?,?,?,?,?,1,0,?)", u["id"], name, price, cat, info, fn, now())
    return {"ok": True}

@app.post("/api/products/{pid}/toggle")
def toggle(pid: int, u=Depends(seller)):
    run("update products set avail=1-avail where id=? and shop=?", pid, u["id"]); return {"ok": True}

@app.delete("/api/products/{pid}")
def delete(pid: int, u=Depends(seller)):
    run("delete from products where id=? and shop=?", pid, u["id"]); return {"ok": True}

@app.post("/api/products/{pid}/promote")  # simulated Rs 49 / 7 days
def promote(pid: int, u=Depends(seller)):
    s = run("select * from shops where owner=?", u["id"])
    if not live(s[0] if s else None): raise HTTPException(400, "Activate a plan first")
    p = run("select ad from products where id=? and shop=?", pid, u["id"])
    if not p: raise HTTPException(404, "Not found")
    run("update products set ad=? where id=?", max(now(), p[0]["ad"]) + AD_DAYS * 86400000, pid)
    return {"ok": True}

def card(p, lat, lng):
    d = km(lat, lng, p["lat"], p["lng"]) if lat is not None and lng is not None else None
    return {"id": p["id"], "name": p["name"], "price": p["price"], "cat": p["cat"], "info": p["info"], "img": p["img"],
            "shop_id": p["shop"], "shop_name": p["shop_name"], "address": p["address"], "dist": d, "ad": p["ad"] > now()}

JOIN = "select p.*, s.name shop_name, s.address, s.lat, s.lng, s.plan, s.until from products p join shops s on s.owner=p.shop "

@app.get("/api/search")
def search(q: str = "", cat: str = "", lat: Optional[float] = None, lng: Optional[float] = None, radius: float = 10, u=Depends(buyer)):
    words, out = q.lower().split(), []
    for p in run(JOIN + "where p.avail=1"):
        if not live(p) or (cat and p["cat"] != cat): continue
        if not all(w in f'{p["name"]} {p["info"]} {p["cat"]}'.lower() for w in words): continue
        c = card(p, lat, lng)
        if c["dist"] is not None and c["dist"] > radius: continue
        out.append(c)
    out.sort(key=lambda c: (not c["ad"], c["dist"] if c["dist"] is not None else 1e9))
    if q.strip(): run("insert into history values(?,?,?)", u["id"], q.strip(), now())
    return out

@app.get("/api/history")  # only the logged-in buyer's own searches
def history(u=Depends(buyer)):
    return [r["q"] for r in run("select q from history where uid=? group by q order by max(t) desc limit 8", u["id"])]

@app.get("/api/products/{pid}")  # opening a product counts as one view
def product(pid: int, lat: Optional[float] = None, lng: Optional[float] = None, u=Depends(buyer)):
    r = run(JOIN + "where p.id=?", pid)
    if not r: raise HTTPException(404, "Not found")
    run("insert or ignore into events values(?,?,?,1,0)", pid, u["id"], r[0]["shop"])
    e = run("select i from events where pid=? and uid=?", pid, u["id"])
    return {**card(r[0], lat, lng), "interested": bool(e[0]["i"])}

@app.post("/api/products/{pid}/interest")
def interest(pid: int, u=Depends(buyer)):
    r = run("select shop from products where id=?", pid)
    if not r: raise HTTPException(404, "Not found")
    run("insert or ignore into events values(?,?,?,1,0)", pid, u["id"], r[0]["shop"])
    run("update events set i=1-i where pid=? and uid=?", pid, u["id"]); return {"ok": True}

@app.get("/api/shops/{sid}")
def shop_profile(sid: int, lat: Optional[float] = None, lng: Optional[float] = None, u=Depends(buyer)):
    s = run("select * from shops where owner=?", sid)
    if not s: raise HTTPException(404, "Not found")
    rv = run("select stars,text,name from reviews where shop=? order by t desc", sid)
    ps = [card(p, lat, lng) for p in run(JOIN + "where p.avail=1 and p.shop=?", sid)]
    return {"id": sid, "name": s[0]["name"], "address": s[0]["address"], "products": ps, "reviews": rv,
            "dist": km(lat, lng, s[0]["lat"], s[0]["lng"]) if lat is not None and lng is not None else None,
            "rating": sum(r["stars"] for r in rv) / len(rv) if rv else 0}

@app.post("/api/shops/{sid}/review")
def review(sid: int, r: ReviewIn, u=Depends(buyer)):
    if not 1 <= r.stars <= 5 or not r.text.strip(): raise HTTPException(400, "Add stars and a short review")
    run("insert or replace into reviews values(?,?,?,?,?,?)", sid, u["id"], r.stars, r.text.strip()[:500], r.name[:30], now())
    return {"ok": True}

app.mount("/uploads", StaticFiles(directory=DATA + "/uploads"))
def page(name):
    def handler():
        p = os.path.join(HERE, name)
        if not os.path.exists(p): raise HTTPException(404, name + " is missing from the GitHub repo root")
        return FileResponse(p)
    return handler
for route, name in {"/": "index.html", "/manifest.json": "manifest.json", "/sw.js": "sw.js", "/icon-192.png": "icon-192.png", "/icon-512.png": "icon-512.png"}.items():
    app.add_api_route(route, page(name), methods=["GET"], include_in_schema=False)
