import json, os, re, tempfile
from datetime import datetime, timezone, timedelta, date

MYT = timezone(timedelta(hours=8))
MIN_DRAW_DATE = date(1985, 1, 1)

def is_plausible_date(ymd, today=None):
    try:
        d = datetime.strptime(ymd, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    today = today or datetime.now(MYT).date()
    return MIN_DRAW_DATE <= d <= today + timedelta(days=1)  # +1 天容忍时差

def to_ymd(s):
    if not s:
        return None
    s = str(s).strip().split("T")[0].split(" ")[0]
    for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None

def to_dmy(s):
    y = to_ymd(s)
    return datetime.strptime(y, "%Y-%m-%d").strftime("%d-%m-%Y") if y else ""

NUM_RE = {
    "default": re.compile(r"^\d{4}$"),
    "damacai_1p3d": re.compile(r"^\d{3} ?\d{3}$"),
}
FOUR_D = {"magnum", "damacai", "toto", "singapore", "sandakan", "sabah",
          "sarawak_cashsweep", "grand_dragon", "perdana4d", "lucky_hari",
          "damacai_1p3d"}

PLACEHOLDER_PRIZES = {"", "-", "----", "****", "******"}
META_KEYS = {"draw_date", "draw_no", "global_draw_no", "type", "draw_time"}
PRIZE_LIST_LIMIT = 20            # 4D 实际最多 13 个
MAX_PAYLOAD_BYTES = 64 * 1024    # 单家公司单期数据上限

CONFLICTS = []   # 本次运行的头奖冲突（只追加，不重绑）

def clean_prizes(value, pat=None, limit=PRIZE_LIST_LIMIT):
    if not isinstance(value, list):
        return []
    cleaned = []
    for item in value:
        if not isinstance(item, str):
            continue
        item = item.strip()
        if not item or item in PLACEHOLDER_PRIZES:
            continue
        if pat is not None and not pat.match(item):   # 逐项格式校验
            continue
        cleaned.append(item)
    return cleaned[:limit]

def completeness(d):
    """一条开奖记录里“非空奖号”的数量"""
    def walk(v):
        if isinstance(v, dict):
            return sum(walk(x) for x in v.values())
        if isinstance(v, (list, tuple)):
            return sum(walk(x) for x in v)
        s = "" if v is None else str(v).strip()
        return 0 if s in PLACEHOLDER_PRIZES else 1
    return sum(walk(v) for k, v in d.items() if k not in META_KEYS)

def normalize_draw_no(value):
    """统一期号为 N/YY；空值或无法识别保持原样。"""
    if not isinstance(value, str):
        return value
    s = value.strip()
    m = re.fullmatch(r"(\d+)\s*[-/]\s*(\d{2})", s)
    return f"{m.group(1)}/{m.group(2)}" if m else s

def is_valid_4d(d, company="default"):
    if not isinstance(d, dict):
        return False
    pat = NUM_RE.get(company, NUM_RE["default"])
    if not all(isinstance(d.get(k), str) and pat.match(d[k]) for k in ("1st", "2nd", "3rd")):
        return False
    return isinstance(d.get("special"), list) and isinstance(d.get("consolation"), list)

LOTTO_SPEC = {"singapore_toto": (1, 49, 7)}   # (最小值, 最大值, 号码个数)

def is_valid_lotto(d, company):
    nums = d.get("winning_numbers")
    if nums is None:               # 该玩法没有 winning_numbers 字段，不适用
        return True
    if not isinstance(nums, list) or not nums:
        return False
    try:
        vals = [int(str(x).strip()) for x in nums]
    except (TypeError, ValueError):
        return False
    lo, hi, count = LOTTO_SPEC.get(company, (1, 99, None))
    if count is not None and len(vals) != count:
        return False
    return all(lo <= v <= hi for v in vals) and len(set(vals)) == len(vals)

def resolve_date(d, now=None):
    ymd = to_ymd(d.get("draw_date"))
    return (ymd, False) if ymd else ((now or datetime.now(MYT)).strftime("%Y-%m-%d"), True)


def atomic_write_json(path, obj):
    new = json.dumps(obj, ensure_ascii=False, indent=2)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == new:
                return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True

def _stored_ymd(path):
    try:
        with open(path, encoding="utf-8") as f:
            return to_ymd(json.load(f).get("draw_date"))
    except (OSError, ValueError, AttributeError):
        return None

def save_json(company, data, base="docs/data", allow_inferred_date=False):
    if company in FOUR_D and not is_valid_4d(data, company):
        print(f"❌ {company} 数据未通过校验，保留旧文件")
        return False
    ymd, inferred = resolve_date(data)
    if not is_plausible_date(ymd):
        print(f"❌ {company} 日期 {ymd} 不在合理范围，拒绝写入")
        return False
    if inferred and not allow_inferred_date:
        print(f"❌ {company} 缺少或无法解析 draw_date，拒绝猜测为今天，保留旧文件")
        return False
    data = {**data, "draw_date": to_dmy(ymd)}
    for key in ("draw_no", "global_draw_no"):
        if key in data:
            data = {**data, key: normalize_draw_no(data.get(key))}

    pat = NUM_RE.get(company, NUM_RE["default"])
    if company in FOUR_D:
        data = {**data,
                "special": clean_prizes(data.get("special"), pat),
                "consolation": clean_prizes(data.get("consolation"), pat)}
        if company in ("grand_dragon", "lucky_hari"):
            for key in ("special", "consolation"):
                if len(data.get(key) or []) < 10:
                    print(f"⚠️ {company} {key} 少于 10 个号码，可能来源字段映射不全")
        if company == "damacai_1p3d":
            for k in ("1st", "2nd", "3rd"):
                v = data.get(k)
                if isinstance(v, str):
                    data = {**data, k: v.replace(" ", "")}
            data = {**data,
                    "special": [x.replace(" ", "") if isinstance(x, str) else x for x in data.get("special", [])],
                    "consolation": [x.replace(" ", "") if isinstance(x, str) else x for x in data.get("consolation", [])]}
    else:
        for key in ("special", "consolation"):
            if key in data:
                data = {**data, key: clean_prizes(data.get(key), limit=None)}  # 不套 4D 正则

    if not is_valid_lotto(data, company):
        print(f"❌ {company} winning_numbers 校验失败，拒绝写入")
        return False
    
    if len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > MAX_PAYLOAD_BYTES:
        print(f"❌ {company} 数据体积超限，拒绝写入")
        return False

    month = ymd[:7]
    archive_path = os.path.join(base, "archive", f"{month}.json")
    monthly = {}
    if os.path.exists(archive_path):
        try:
            with open(archive_path, encoding="utf-8") as f:
                loaded = json.load(f)
        except (OSError, ValueError) as e:
            print(f"❌ {company} 月度归档 {archive_path} 无法解析 ({e!r})，拒绝覆盖，请人工修复")
            return False
        if not isinstance(loaded, dict):
            print(f"❌ {company} 月度归档 {archive_path} 顶层不是对象，拒绝覆盖")
            return False
        monthly = loaded

    existing = (monthly.get(ymd) or {}).get(company)
    if (isinstance(existing, dict) and completeness(data) < completeness(existing)
            and os.getenv("ALLOW_DOWNGRADE") != "1"):
        print(f"⏭️ {company} {ymd} 新数据比已有记录更残缺，保留旧数据")
        return False

    if isinstance(existing, dict) and os.getenv("ALLOW_OVERWRITE") != "1":
        for k in ("1st", "2nd", "3rd"):
            old, new = existing.get(k), data.get(k)
            if (isinstance(old, str) and isinstance(new, str)
                    and old.strip() not in PLACEHOLDER_PRIZES
                    and new.strip() not in PLACEHOLDER_PRIZES and old != new):
                CONFLICTS.append({"company": company, "date": ymd, "field": k, "stored": old, "incoming": new})
                print(f"🚨 {company} {ymd} 头奖冲突 {k}: 库内 {old} ≠ 新值 {new}，拒绝覆盖")
                return False

    root = os.path.join(base, f"{company}.json")
    prev = _stored_ymd(root)
    if prev and not is_plausible_date(prev):
        prev = None  # 存量非法高水位失效，允许真实日期覆盖
    if prev and ymd < prev:
        print(f"⏭️ {company} 来源日期 {ymd} 早于现有 {prev}，不覆盖根文件")
        changed = False
    else:
        changed = atomic_write_json(root, data)

    monthly.setdefault(ymd, {})[company] = data
    atomic_write_json(archive_path, monthly)
    return changed
