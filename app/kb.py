"""SOP / FMEA knowledge base (sample documents written for the demo). RPN = S×O×D computed by code."""
import csv, re
from . import config


def sop_sections() -> list[dict]:
    out = []
    for p in sorted(config.DOCS_DIR.glob("sop*.md")) + sorted(config.DOCS_DIR.glob("uploaded_*.md")):
        cur = None
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^#{2,3}\s+(\d+(?:\.\d+)*)\.?\s+(.*)", line)
            if m:
                cur = {"id": m.group(1), "title": m.group(2).strip(), "text": "", "file": p.name}
                out.append(cur)
            elif cur is not None:
                cur["text"] += line + "\n"
    for s in out:
        s["text"] = s["text"].strip()
    return out


def fmea_rows() -> list[dict]:
    rows = []
    for p in sorted(config.DOCS_DIR.glob("fmea*.csv")):
        with open(p, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    S, O, D = int(r["S"]), int(r["O"]), int(r["D"])
                except (KeyError, ValueError):
                    continue
                rows.append({"item": r.get("item"), "failure_mode": r.get("failure_mode"), "effect": r.get("effect"),
                             "cause": r.get("cause"), "S": S, "O": O, "D": D, "RPN": S * O * D, "action": r.get("action")})
    rows.sort(key=lambda r: -r["RPN"])
    return rows


def search(keywords: list[str], limit: int = 4) -> dict:
    kws = [k.lower() for k in keywords if k]
    def score(t):
        t = t.lower()
        return sum(t.count(k) for k in kws)
    sops = sorted(sop_sections(), key=lambda s: -score(s["title"] + " " + s["text"]))
    fm = [r for r in fmea_rows() if score(" ".join(str(v) for v in r.values())) > 0]
    return {"sop": [s for s in sops if score(s["title"] + " " + s["text"]) > 0][:limit], "fmea": fm[:limit]}


CLASS_KEYWORDS = {"pouch_dent": ["pouch_dent", "móp"], "pouch_scratch": ["pouch_scratch", "xước"],
                  "pouch_fold": ["pouch_fold", "gấp", "nhăn"], "pouch_contamination": ["pouch_contamination", "nhiễm bẩn", "dị vật"]}
