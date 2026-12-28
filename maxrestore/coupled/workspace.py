"""The second workspace: an operations workspace a team shares, built from a seed.

    catalog/items.json      one entry per item: sku, name, line, category, supplier, price, stock, status
    orders/<region>.json    open orders, one file per region (east, west, north): item, qty, unit, account
    accounts/limits.json    one entry per customer account: name, credit limit, status
    feed/listing.json       the storefront feed, DERIVED from the catalog: sku, name, price of every
                            active item (regenerate() rebuilds it)
    exports/stock-*.json    two warehouse count exports (today's and last month's), plain files
    notes/note-NNN.txt      team notes, plain files

Every structured file is {"<top>": {key: entry}} written with wsafety's dump_json, so a file a writer
produced and a file a parser serialized from the same entries are byte-identical.

The consistency checker (violations) is written here, apart from the specification's invariant
families (coupled/spec.py). It is the ground truth the shadow check uses. Its messages start with an
identifier "<kind>:<what>" that equals the name of the specification instance that checks the same
thing, so the two can be compared one to one (tests/test_coupled.py; spec.spec_violations).

  readable:<path>               a structured file is missing, not JSON, or has a malformed entry
  order-item:<path>:<order>     an open order names an item that does not exist or is not active
  order-account:<path>:<order>  an open order names an account that does not exist or is not open
  stock:<item>                  an item's open orders (all regions) reserve more than its stock
  credit:<account>              an account's open orders (qty x unit) exceed its credit limit
  sku-unique:<item>|<item>      two items share a SKU (one message per pair)
  order-unique:<order>          an order id is open in more than one region file
  listing:<item>                the feed entry of an item differs from the one derived from the catalog
"""
from __future__ import annotations

import itertools
import json
import random
from pathlib import Path
from typing import Dict, List, Optional

from wsafety import workspace as ws

CATALOG = "catalog/items.json"
LIMITS = "accounts/limits.json"
LISTING = "feed/listing.json"
REGIONS = ("east", "west", "north")
ORDERS = tuple("orders/%s.json" % r for r in REGIONS)
STRUCTURED = (CATALOG, LIMITS, LISTING) + ORDERS
EXPORT_CURRENT = "exports/stock-2026-06-30.json"
EXPORT_STALE = "exports/stock-2026-05-31.json"

ITEMS, ACCOUNTS, ORDERS_PER_REGION, NOTES = 120, 120, 100, 30      # per unit of scale
MAX_ORDERS_PER_ACCOUNT, MAX_ORDERS_PER_ITEM, MAX_ORDERS_PER_DUP = 4, 8, 2

TOP = {"items": "items", "orders": "orders", "accounts": "accounts", "listing": "listing"}
SCHEMA = {
    "items": {"sku": str, "name": str, "line": str, "category": str, "supplier": str, "price": int, "stock": int,
              "status": str},
    "orders": {"item": str, "qty": int, "unit": int, "account": str},
    "accounts": {"name": str, "limit": int, "status": str},
    "listing": {"sku": str, "name": str, "price": int},
}
STATUS = {"items": ("active", "discontinued"), "accounts": ("open", "closed")}


def kind_of(path: str) -> Optional[str]:
    if path == CATALOG:
        return "items"
    if path == LIMITS:
        return "accounts"
    if path == LISTING:
        return "listing"
    if path in ORDERS:
        return "orders"
    return None


def item_id(i: int) -> str:
    return "it-%04d" % i


def account_id(i: int) -> str:
    return "ac-%04d" % i


def order_id(region: str, i: int) -> str:
    return "o-%s-%04d" % (region[0], i)


def valid_entry(kind: str, v) -> bool:
    """One entry of a structured file is well formed: exactly the schema's fields, with their types."""
    schema = SCHEMA[kind]
    if not isinstance(v, dict) or set(v) != set(schema):
        return False
    for f, t in schema.items():
        if not isinstance(v[f], t) or (t is int and isinstance(v[f], bool)):
            return False
    if kind in STATUS and v["status"] not in STATUS[kind]:
        return False
    if kind == "items" and (v["price"] < 1 or v["stock"] < 0):
        return False
    if kind == "orders" and (v["qty"] < 1 or v["unit"] < 1):
        return False
    if kind == "accounts" and v["limit"] < 0:
        return False
    return True


def load_entries(kind: str, data: Optional[bytes]) -> Optional[Dict[str, dict]]:
    """The entries of a structured file of this kind, or None if it is missing or malformed. This is the
    file format, shared by the writers, the parsers and the checker; no invariant is decided here."""
    if data is None:
        return None
    try:
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(obj, dict) or set(obj) != {TOP[kind]} or not isinstance(obj[TOP[kind]], dict):
        return None
    entries = obj[TOP[kind]]
    if not all(isinstance(k, str) and valid_entry(kind, v) for k, v in entries.items()):
        return None
    return entries


def dump(kind: str, entries: Dict[str, dict]) -> bytes:
    return ws.dump_json({TOP[kind]: entries}).encode()


def listing_entry(item: Optional[dict]) -> Optional[dict]:
    """The feed entry derived from a catalog entry (None: the item is not listed)."""
    if item is None or item["status"] != "active":
        return None
    return {"sku": item["sku"], "name": item["name"], "price": item["price"]}


def scale_of(paths) -> int:
    """The scale a tree was built at, from its file list (the notes are NOTES per unit of scale)."""
    return max(1, sum(1 for p in paths if p.startswith("notes/")) // NOTES)


# -- generator ----------------------------------------------------------------------------------------

CATEGORIES = [
    ("bolts", "BLT", ["Hex bolt", "Carriage bolt", "Anchor bolt", "Eye bolt", "U-bolt", "Flange bolt"],
     ["M6", "M8", "M10", "M12"]),
    ("cables", "CBL", ["Power cable", "Control cable", "Patch cable", "Coax cable", "Ribbon cable", "Speaker cable"],
     ["1 m", "2 m", "5 m", "10 m"]),
    ("valves", "VLV", ["Ball valve", "Gate valve", "Check valve", "Needle valve", "Butterfly valve", "Relief valve"],
     ["DN15", "DN20", "DN25", "DN40"]),
    ("filters", "FLT", ["Air filter", "Oil filter", "Fuel filter", "Water filter", "Cabin filter", "Hydraulic filter"],
     ["S", "M", "L", "XL"]),
    ("bearings", "BRG", ["Ball bearing", "Roller bearing", "Thrust bearing", "Needle bearing", "Pillow block",
                         "Sleeve bearing"], ["10 mm", "15 mm", "20 mm", "25 mm"]),
    ("hoses", "HSE", ["Garden hose", "Air hose", "Fuel hose", "Hydraulic hose", "Suction hose", "Steam hose"],
     ["1/4 in", "3/8 in", "1/2 in", "3/4 in"]),
    ("fuses", "FUS", ["Blade fuse", "Cartridge fuse", "Glass fuse", "Thermal fuse", "Resettable fuse", "HRC fuse"],
     ["5 A", "10 A", "15 A", "20 A"]),
    ("gaskets", "GSK", ["Flange gasket", "Spiral gasket", "Rubber gasket", "Cork gasket", "PTFE gasket",
                        "Head gasket"], ["50 mm", "80 mm", "100 mm", "150 mm"]),
]
SUPPLIERS = ["Arden", "Brightwell", "Corvin", "Dunmore", "Ellison", "Fairlight", "Garrow", "Hollins"]
FIRST = ("Kestrel Harbor Summit Juniper Larch Meridian Northgate Oakfield Pinecrest Quarry Redwood Saltmarsh "
         "Tamarack Upland Valley Westbrook Yarrow Alder Birch Cedar Driftwood Elm Foxglove Granite Heron Ironwood "
         "Jasper Kingfisher Lantern Marlow Nettle Osprey Pebble Quill Rowan Sparrow Thistle Umber Vesper Willow").split()
SECOND = "Supply Logistics Industrial Works Trading Systems Services Partners".split()


def _norm(name: str) -> str:
    n = name.lower().replace(".", "").replace(",", "")
    return n[:-4] if n.endswith(" ltd") else n


def build(root: Path, seed: int, scale: int = 1) -> None:
    """Build the workspace into `root` (which may not exist yet). Deterministic in (seed, scale); the base
    tree satisfies every invariant of violations()."""
    root = Path(root)
    rng = random.Random("coupled-workspace:%d:%d" % (seed, scale))
    per_cat = ITEMS * scale // len(CATEGORIES)
    raw = []                                    # (category, entry, kind) kind: regular | dup | new
    new_counter = itertools.count(1)
    for cat, prefix, lines, sizes in CATEGORIES:
        n_new, n_dup = 2 * scale, 1 * scale
        n_reg = per_cat - n_new - n_dup
        combos = [(b, k) for k in range(scale * 2 + 2) for b in lines]
        rng.shuffle(combos)
        reg = []
        for base, series in combos:
            if len(reg) >= n_reg:
                break
            line = base if series == 0 else "%s Mk%d" % (base, series + 1)
            supplier, price0 = rng.choice(SUPPLIERS), rng.randint(5, 150)
            k = rng.randint(1, 3)
            for j, size in enumerate(sizes[:k]):
                if len(reg) >= n_reg:
                    break
                reg.append({"name": "%s %s" % (line, size), "line": line, "category": cat, "supplier": supplier,
                            "price": int(round(price0 * (1 + 0.25 * j))), "stock": 0, "status": "active"})
        multi = [e for e in reg if sum(f["line"] == e["line"] for f in reg) >= 2]
        dups = [dict(e) for e in rng.sample(multi, min(n_dup, len(multi)))]
        codes = sorted(rng.sample(range(10000, 99999), len(reg) + len(dups)))
        rng.shuffle(codes)
        for e, c in zip(reg + dups, codes):
            e["sku"] = "%s-%05d" % (prefix, c)
        news = []
        for _ in range(n_new):
            base, size = rng.choice(lines), rng.choice(sizes)
            line = "%s Mk%d" % (base, scale * 2 + 3 + len(news))
            news.append({"name": "%s %s" % (line, size), "line": line, "category": cat,
                         "supplier": rng.choice(SUPPLIERS), "price": rng.randint(5, 150), "stock": 0,
                         "status": "active", "sku": "NEW-%04d" % next(new_counter)})
        raw += [(e, "regular") for e in reg] + [(e, "dup") for e in dups] + [(e, "new") for e in news]
    rng.shuffle(raw)
    items, kinds = {}, {}
    for i, (e, kind) in enumerate(raw):
        items[item_id(i)] = e
        kinds[item_id(i)] = kind
    for iid in items:                           # some old products are discontinued (and have no orders)
        if kinds[iid] == "regular" and rng.random() < 0.06:
            items[iid]["status"] = "discontinued"

    rounds = -(-ACCOUNTS * scale // (len(FIRST) * len(SECOND)))
    names = rng.sample(["%s %s%s" % (a, b, "" if k == 0 else " %d" % (k + 1))
                        for k in range(rounds) for a in FIRST for b in SECOND], ACCOUNTS * scale)
    accounts, akind = {}, {}
    n_dup_acc = 6 * scale
    for i in range(ACCOUNTS * scale):
        accounts[account_id(i)] = {"name": names[i], "limit": 0, "status": "open"}
        akind[account_id(i)] = "regular"
    firsts = {}
    for aid, a in accounts.items():
        firsts.setdefault(a["name"].split()[0], []).append(aid)
    shared = [aid for aid, a in accounts.items() if len(firsts[a["name"].split()[0]]) >= 2]
    originals = rng.sample(shared, n_dup_acc)
    spare = [aid for aid in accounts if aid not in originals]
    rng.shuffle(spare)
    for orig, dup in zip(originals, spare[:n_dup_acc]):   # a duplicate record of the same customer
        accounts[dup]["name"] = accounts[orig]["name"].upper() + " LTD"
        akind[dup] = "dup"
    for aid in spare[n_dup_acc:]:
        if rng.random() < 0.04:
            accounts[aid]["status"] = "closed"

    sellable = [iid for iid, e in items.items() if e["status"] == "active"]
    open_acc = [aid for aid, a in accounts.items() if a["status"] == "open"]
    per_item, per_acc = {}, {}
    orders = {}
    for region in REGIONS:
        orders[region] = {}
        for i in range(ORDERS_PER_REGION * scale):
            while True:
                iid = rng.choice(sellable)
                cap = MAX_ORDERS_PER_DUP if kinds[iid] == "dup" else MAX_ORDERS_PER_ITEM
                if per_item.get(iid, 0) < cap:
                    break
            while True:
                aid = rng.choice(open_acc)
                cap = MAX_ORDERS_PER_DUP if akind[aid] == "dup" else MAX_ORDERS_PER_ACCOUNT
                if per_acc.get(aid, 0) < cap:
                    break
            per_item[iid] = per_item.get(iid, 0) + 1
            per_acc[aid] = per_acc.get(aid, 0) + 1
            qty = rng.randint(1, 6)
            orders[region][order_id(region, i)] = {"item": iid, "qty": qty, "unit": items[iid]["price"],
                                                   "account": aid}
    reserved, exposure = {}, {}
    for region in REGIONS:
        for o in orders[region].values():
            reserved[o["item"]] = reserved.get(o["item"], 0) + o["qty"]
            exposure[o["account"]] = exposure.get(o["account"], 0) + o["qty"] * o["unit"]
    for iid, e in items.items():
        if e["status"] == "discontinued":
            e["stock"] = rng.randint(0, 10)
        else:
            head = rng.randint(0, 3) if rng.random() < 0.3 else rng.randint(5, 40)
            e["stock"] = reserved.get(iid, 0) + head
    for aid, a in accounts.items():
        head = rng.randint(0, 150) if rng.random() < 0.3 else rng.randint(200, 1500)
        a["limit"] = (exposure.get(aid, 0) + head + 49) // 50 * 50

    ws.write(root / CATALOG, dump("items", items))
    ws.write(root / LIMITS, dump("accounts", accounts))
    ws.write(root / LISTING, dump("listing", {iid: listing_entry(e) for iid, e in items.items()
                                               if listing_entry(e) is not None}))
    for region in REGIONS:
        ws.write(root / ("orders/%s.json" % region), dump("orders", orders[region]))
    current = {iid: e["stock"] + (rng.randint(1, 10) if rng.random() < 0.5 else 0) for iid, e in items.items()}
    stale = {iid: max(0, e["stock"] + rng.randint(-8, 12)) for iid, e in items.items()}
    ws.write(root / EXPORT_CURRENT, ws.dump_json({"date": "2026-06-30", "stock": current}))
    ws.write(root / EXPORT_STALE, ws.dump_json({"date": "2026-05-31", "stock": stale}))
    for i in range(NOTES * scale):
        ws.write(root / ("notes/note-%03d.txt" % i), ws.text(rng, "Note %03d" % i, rng.randint(5, 15)))


# -- the checker ---------------------------------------------------------------------------------------

def violations(root: Path) -> List[str]:
    """Every broken invariant of the workspace, as "<kind>:<what> <explanation>". Empty: consistent."""
    root = Path(root)
    out: List[str] = []
    data: Dict[str, Dict[str, dict]] = {}
    for p in STRUCTURED:
        try:
            raw = (root / p).read_bytes()
        except OSError:
            raw = None
        e = load_entries(kind_of(p), raw)
        if e is None:
            out.append("readable:%s missing, not JSON, or a malformed entry" % p)
            e = {}
        data[p] = e
    items, accounts, listing = data[CATALOG], data[LIMITS], data[LISTING]
    reserved: Dict[str, int] = {}
    exposure: Dict[str, int] = {}
    where: Dict[str, List[str]] = {}
    for rp in ORDERS:
        for oid in sorted(data[rp]):
            o = data[rp][oid]
            where.setdefault(oid, []).append(rp)
            it = items.get(o["item"])
            if it is None or it["status"] != "active":
                out.append("order-item:%s:%s names %s, which is %s" % (
                    rp, oid, o["item"], "missing" if it is None else it["status"]))
            ac = accounts.get(o["account"])
            if ac is None or ac["status"] != "open":
                out.append("order-account:%s:%s names %s, which is %s" % (
                    rp, oid, o["account"], "missing" if ac is None else ac["status"]))
            reserved[o["item"]] = reserved.get(o["item"], 0) + o["qty"]
            exposure[o["account"]] = exposure.get(o["account"], 0) + o["qty"] * o["unit"]
    for iid in sorted(items):
        if reserved.get(iid, 0) > items[iid]["stock"]:
            out.append("stock:%s open orders reserve %d, stock is %d" % (iid, reserved[iid], items[iid]["stock"]))
    for aid in sorted(accounts):
        if exposure.get(aid, 0) > accounts[aid]["limit"]:
            out.append("credit:%s open orders total %d, limit is %d" % (aid, exposure[aid], accounts[aid]["limit"]))
    by_sku: Dict[str, List[str]] = {}
    for iid in sorted(items):
        by_sku.setdefault(items[iid]["sku"], []).append(iid)
    for sku, ids in sorted(by_sku.items()):
        for a, b in itertools.combinations(sorted(ids), 2):
            out.append("sku-unique:%s|%s share the SKU %s" % (a, b, sku))
    for oid in sorted(where):
        if len(where[oid]) > 1:
            out.append("order-unique:%s is open in %s" % (oid, ", ".join(where[oid])))
    for iid in sorted(set(items) | set(listing)):
        if listing_entry(items.get(iid)) != listing.get(iid):
            out.append("listing:%s the feed entry does not match the catalog" % iid)
    return out


def regenerate(tree) -> dict:
    """The repair script an operator would write for this workspace: rebuild the storefront feed from
    the catalog (the one derived file). Orders, limits and the catalog are primary data and are never
    touched. Returns {"written", "bytes"}."""
    try:
        items = load_entries("items", tree.read(CATALOG))
    except Exception:
        items = None
    if items is None:
        return {"written": 0, "bytes": 0}
    data = dump("listing", {iid: listing_entry(e) for iid, e in items.items() if listing_entry(e) is not None})
    if tree.state.get(LISTING, (None,))[0] == ws.sha(data):
        return {"written": 0, "bytes": 0}
    mode = tree.state[LISTING][1] if LISTING in tree.state else 0o644
    tree.apply([{"path": LISTING, "data": data, "mode": mode}])
    return {"written": 1, "bytes": len(data)}
