"""Hidden checks of the small project. Run in the project's folder."""
import io, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.getcwd()); sys.dont_write_bytecode = True
good, all_ = 0, []
def check(name, f):
    try: ok = bool(f())
    except Exception as e: ok = False; name += f" ({type(e).__name__}: {e})"
    all_.append((name[:200], ok))
from shop.models import ShopError
from shop.store import Store
def raises(f):
    try: f()
    except ShopError: return True
    return False
def shop():
    s = Store(); s.add_product("cup", "Cup", 500, 10, ["kitchen"]); s.add_product("pen", "Pen", 125, 30); return s
tmp = tempfile.mkdtemp()
def cli(*a, code=0):
    r = subprocess.run([sys.executable, "-m", "shop", "--file", f"{tmp}/s.json", *a], capture_output=True, text=True); assert r.returncode == code, r.stderr[-200:]; return r.stdout + r.stderr
def csv_file(text):
    p = f"{tmp}/p.csv"; open(p, "w", encoding="utf-8").write(text); return p
def bring(s, text):
    from shop.importer import import_products
    p = csv_file(text)
    try: return import_products(s, open(p, encoding="utf-8", newline=""))
    except (TypeError, OSError, AttributeError): return import_products(s, p)
check("remise", lambda: shop().place_order("A", [("cup", 2)], discount=10).total == 900)
check("remise arrondie pour le client", lambda: shop().place_order("A", [("pen", 1)], discount=10).total == 112)
check("remise 100", lambda: shop().place_order("A", [("pen", 1)], discount=100).total == 0)
check("remises refusées", lambda: all(raises(lambda: shop().place_order("A", [("pen", 1)], discount=d)) for d in (-1, 101, 2.5)))
check("remise refusée ne change rien", lambda: (lambda s: raises(lambda: s.place_order("A", [("pen", 1)], discount=101)) and s.product("pen").stock == 30 and not s.orders)(shop()))
def old():
    p = f"{tmp}/old.json"; json.dump({"products": [], "orders": [{"number": 1, "customer": "A", "status": "cancelled", "lines": [{"sku": "x", "quantity": 1, "price": 100}]}]}, open(p, "w")); s = Store(p); s.save(); return s.orders[0], json.load(open(p))["orders"][0]
check("vieux fichier lu", lambda: old()[0].total == 100 and old()[0].discount == 0)
check("ancienne orthographe convertie", lambda: old()[0].status == "canceled" and old()[1]["status"] == "canceled")
check("remise gardée dans le fichier", lambda: (cli("add", "cup", "Cup", "5", "--stock", "9"), cli("order", "Ada ", "cup*2", "--discount", "10"), Store(f"{tmp}/s.json").orders[0].total == 900)[-1])
H = "sku,name,price,stock,tags\n"
check("import", lambda: (lambda s: tuple(bring(s, H + 'cup,Mug,6.50,4,a;b\nbag,"Bag, big",12,,\n')) == (1, 1) and (s.product("cup").name, s.product("cup").price, s.product("cup").stock, s.product("cup").tags) == ("Mug", 650, 4, ["a", "b"]) and s.product("bag").name == "Bag, big" and s.product("bag").stock == 0 and s.product("bag").tags == [])(shop()))
def bad(row, n):
    s = shop()
    try: bring(s, H + "new,New,1,1,\n" + row)
    except ShopError as e: return str(n) in str(e) and "new" not in s.products and s.product("cup").price == 500
    return False
for name, row in (("prix faux", "cup,Cup,abc,1,\n"), ("stock négatif", "cup,Cup,1,-1,\n"), ("nom vide", "cup, ,1,1,\n"), ("stock faux", "cup,Cup,1,x,\n")): check(f"import refusé : {name}", lambda: bad(row, 3))
check("commande import", lambda: "Added 1, changed 1." in cli("import", csv_file(H + "cup,Cup,5,9,\nhat,Hat,3,2,\n")))
check("import en erreur : code 1", lambda: "3" in cli("import", csv_file(H + "hat,Hat,3,2,\ncup,Cup,zz,9,\n"), code=1))
def aligned():
    from shop.reports import stock_report
    s = shop(); s.add_product("tv", "TV", 123456, 1); L = stock_report(s).split("\n"); return len({l.index(p) + len(p) for l, p in zip(L[1:], ("5.00", "1.25", "1234.56"))}) == 1 and L[1].endswith("10") and L[3].endswith(" 1")
check("prix alignés à droite", aligned)
check("orders_of", lambda: (lambda s: [s.place_order(c, [("pen", 1)]) for c in ("Ada", "Bob", " ada ")] and [o.number for o in s.orders_of(" ADA")] == [3, 1] and s.orders_of("x") == [])(shop()))
check("commande orders", lambda: "1  open  9.00" in cli("orders", "ADA"))
check("annulation", lambda: (lambda s: (s.place_order("A", [("cup", 2)]), s.cancel(1).status == "canceled" and s.product("cup").stock == 10 and raises(lambda: s.pay(1)))[-1])(shop()))
check("plus d'ancienne orthographe dans les rapports", lambda: "canceled" in cli("cancel", "1"))
r = subprocess.run([sys.executable, "-m", "unittest"], capture_output=True, text=True)
import re
check("tests du projet", lambda: r.returncode == 0 and int(re.search(r"Ran (\d+)", r.stderr)[1]) >= 8)
print(json.dumps(all_, ensure_ascii=False))
