
import os, json, csv, secrets
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, redirect, abort, render_template_string, session, flash

app = Flask(__name__)
app.secret_key = os.environ.get("SHOP_SECRET_KEY", secrets.token_hex(32))
ADMIN_PASSWORD = os.environ.get("SHOP_ADMIN_PASSWORD", "")
PRODUCTS_FILE = "products.json"
EVENTS_FILE = "events.csv"

def load_products():
    if not os.path.exists(PRODUCTS_FILE):
        with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2)
    with open(PRODUCTS_FILE, encoding="utf-8") as f:
        return json.load(f)

def save_products(products):
    with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)

def log_event(event, slug=""):
    fresh = not os.path.exists(EVENTS_FILE)
    with open(EVENTS_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if fresh:
            w.writerow(["timestamp_utc", "event", "product_slug"])
        w.writerow([datetime.now(timezone.utc).isoformat(), event, slug])

def admin_required(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        if not ADMIN_PASSWORD:
            return "Admin disabled. Set SHOP_ADMIN_PASSWORD in environment.", 503
        if not session.get("admin"):
            return redirect("/admin/login")
        return fn(*args, **kwargs)
    return inner

STYLE = """
<style>
body{font-family:system-ui;margin:0;background:#f4f6fa;color:#172033}
header{background:#182a45;color:#fff;padding:32px;text-align:center}
main{max-width:900px;margin:28px auto;padding:0 18px}
.card{background:#fff;padding:22px;border-radius:14px;margin:18px 0;box-shadow:0 3px 12px #0001}
a.btn,button{background:#14744b;color:white;padding:11px 16px;border:0;border-radius:8px;text-decoration:none;cursor:pointer}
input,textarea{width:95%;padding:10px;margin:6px 0}
small{color:#657085}
</style>
"""

@app.route("/")
def home():
    products = load_products()
    brand = os.environ.get("SHOP_BRAND", "Everyday Digital Tools")
    cards = "".join(f"<section class='card'><h2>{p['name']}</h2><p>{p.get('description','')}</p>"
                    f"<b>{p.get('price','$')}</b><p><a class='btn' href='/buy/{p['slug']}'>Get the download</a></p></section>"
                    for p in products)
    return render_template_string(f"<html><head>{STYLE}<title>{brand}</title></head><body>"
        f"<header><h1>{brand}</h1><p>Helpful downloadable tools for everyday life</p></header>"
        f"<main>{cards}<small>Digital products. Please review the product details and checkout terms before purchase.</small></main></body></html>")

@app.route("/buy/<slug>")
def buy(slug):
    p = next((x for x in load_products() if x.get("slug") == slug), None)
    if not p: abort(404)
    url = p.get("checkout_url", "")
    if not url.startswith("https://") or "YOUR-CHECKOUT" in url:
        return "Add a valid hosted checkout URL to products.json before selling.", 503
    log_event("checkout_click", slug)
    return redirect(url, 302)

@app.route("/admin/login", methods=["GET","POST"])
def login():
    if not ADMIN_PASSWORD: return "Set SHOP_ADMIN_PASSWORD to enable admin.", 503
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("password",""), ADMIN_PASSWORD):
            session["admin"] = True
            return redirect("/admin")
        return "Wrong password", 401
    return f"<html>{STYLE}<main><h1>Admin login</h1><form method='post'><input name='password' type='password' required><button>Log in</button></form></main></html>"

@app.route("/admin/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/admin")
@admin_required
def dashboard():
    counts = {}
    if os.path.exists(EVENTS_FILE):
        with open(EVENTS_FILE, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                counts[r["product_slug"]] = counts.get(r["product_slug"],0)+1
    products = load_products()
    rows = "".join(f"<li>{p['name']} — events: {counts.get(p['slug'],0)} — "
                   f"<a href='/admin/promo/{p['slug']}'>Promotion drafts</a></li>" for p in products)
    return render_template_string(f"<html>{STYLE}<main><h1>Business dashboard</h1>"
        "<p>These are tracked checkout clicks, not verified sales or profit.</p><ul>"+rows+"</ul>"
        "<p><a href='/admin/product/new'>Add product</a> | <a href='/admin/logout'>Log out</a></p>"
        "<p>For real order/revenue reporting, connect a verified checkout-provider webhook.</p></main></html>")

@app.route("/admin/product/new", methods=["GET","POST"])
@admin_required
def new_product():
    if request.method == "POST":
        slug = request.form["slug"].strip().lower().replace(" ","-")
        products = load_products()
        if any(p.get("slug")==slug for p in products): return "Slug already exists", 400
        products.append({"slug":slug, "name":request.form["name"], "description":request.form["description"],
                         "price":request.form["price"], "checkout_url":request.form["checkout_url"]})
        save_products(products)
        return redirect("/admin")
    return render_template_string(f"<html>{STYLE}<main><h1>Add product</h1><form method='post'>"
        "<input name='slug' placeholder='slug-like-this' required><input name='name' placeholder='Product name' required>"
        "<textarea name='description' placeholder='Accurate product description' required></textarea>"
        "<input name='price' placeholder='$9' required><input name='checkout_url' placeholder='https://checkout...' required>"
        "<button>Save</button></form></main></html>")

@app.route("/admin/promo/<slug>")
@admin_required
def promo(slug):
    p = next((x for x in load_products() if x.get("slug")==slug), None)
    if not p: abort(404)
    link = request.host_url.rstrip("/") + "/buy/" + slug
    drafts = {
      "Pinterest pin title": p["name"] + " | A practical digital tool",
      "Pinterest pin description": p.get("description","") + " See details: " + link + " #digitaldownload #printable",
      "Email subject": "A simple tool that may help",
      "Email body": "Hi,\\n\\nI made a digital tool: " + p["name"] + ".\\n" + p.get("description","") +
                    "\\n\\nDetails: " + link + "\\n\\nPlease review the product page before purchasing.\\n\\nUnsubscribe/contact details should be included before sending marketing email.",
      "Short social post": p["name"] + ": " + p.get("description","") + " Details: " + link
    }
    return render_template_string(f"<html>{STYLE}<main><h1>Promotion drafts</h1><p>Review, personalize, and post only where allowed. Don't mass-post or spam.</p>"
      + "".join(f"<div class='card'><h3>{k}</h3><textarea rows='5'>{v}</textarea></div>" for k,v in drafts.items())
      + "<a href='/admin'>Dashboard</a></main></html>")

@app.route("/privacy")
def privacy():
    return """<h1>Privacy</h1><p>This starter logs event timestamps, event type, and product slug for basic analytics.
    It does not intentionally log visitor IP addresses or names. Your checkout provider may collect payment/customer
    details under its own policy. Update this notice to reflect every service you actually use.</p><a href="/">Home</a>"""

@app.route("/disclosure")
def disclosure():
    return """<h1>Disclosure</h1><p>Descriptions, pricing, and claims should be accurate. If affiliate links or sponsored products are added,
    clearly disclose that relationship near the link.</p><a href="/">Home</a>"""

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT","5000")), debug=False)
