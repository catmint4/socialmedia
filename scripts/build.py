"""讀取自媒體 Google Sheet，清理、分類後輸出 data/posts.json 給儀表板使用。

資料來源：環境變數 SHEET_ID（Google Sheet 設為「知道連結的人可檢視」）
本機測試：設定 LOCAL_XLSX=路徑 改讀本機檔案
"""
import io, json, os, re, sys, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

PT, TW = ZoneInfo("America/Los_Angeles"), ZoneInfo("Asia/Taipei")
SHORT_SEC = 60  # 短影音上限（秒）
AD_IG_RATIO = 5   # IG：瀏覽次數 ÷ 觸及人數 ≥ 此值，判定為投廣告
AD_REACH_X = 10   # 觸及人數 ≥ 該平台觸及中位數的幾倍，判定為投廣告（FB）

DEFAULT_TOPICS = {  # 主題關鍵字；可在「分類規則」用 規則=主題 的列覆蓋
    "稅務與繼承": "繼承|遺產|贈與|節稅|稅|信託|遺囑",
    "產權與法律": "產權|登記|權狀|律師|法律|糾紛|車位|頂加|借名|預告|謄本|詐騙|地面師|契約|合約",
    "市場與政策": "房市|央行|升息|降息|信用管制|新青安|政策|景氣|通膨|房價|資金|聯準會|關稅|半導體",
    "購屋知識": "預售屋|貸款|首購|換屋|坪數|公設|交屋|驗屋|實價登錄",
    "生活與品牌": "生活|節|快樂|祝福|活動|志工|公益",
}
DEFAULT_PROMO = "企劃銷售|賞屋專線|預約賞屋|接待中心|簽約禮|抽獎|已購客戶|住戶證言"


def load_workbook():
    local = os.environ.get("LOCAL_XLSX")
    if local:
        raw = open(local, "rb").read()
    else:
        sid = os.environ["SHEET_ID"].strip()
        url = f"https://docs.google.com/spreadsheets/d/{sid}/export?format=xlsx"
        with urllib.request.urlopen(url, timeout=120) as r:
            raw = r.read()
        if raw[:2] != b"PK":
            sys.exit("下載失敗：請確認 Google Sheet 已設為「知道連結的任何人可檢視」")
    return pd.read_excel(io.BytesIO(raw), sheet_name=None, dtype=str)


def num(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def s(v):
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def meta_time(v):
    """Meta 匯出時間為美國太平洋時間 MM/DD/YYYY HH:MM，轉台灣時間"""
    v = s(v)
    for fmt in ("%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(v, fmt).replace(tzinfo=PT).astimezone(TW)
        except ValueError:
            pass
    return None


def yt_date(v):
    v = s(v)
    for fmt in ("%b %d, %Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(v, fmt).replace(tzinfo=TW)
        except ValueError:
            pass
    return None


def key_of(link):
    link = s(link).split("?")[0].rstrip("/")
    return link.lower()


def first_line(t, n=70):
    t = re.sub(r"\s+", " ", s(t)).strip()
    return t[:n] + ("…" if len(t) > n else "")


def fmt_of(kind, sec):
    sec = sec or 0
    video_kind = any(k in kind for k in ("短片", "Reel", "影片", "Video"))
    if video_kind or sec > 0:
        return "短影音" if 0 < sec <= SHORT_SEC or (video_kind and sec == 0) else "長影音"
    return "貼文"


def meta_rows(df, platform):
    out = []
    for _, r in df.iterrows():
        link = s(r.get("永久連結"))
        if not link:
            continue
        if "instagram.com" in link:
            plat = "IG"
        elif "facebook.com" in link:
            plat = "FB"
        else:
            plat = platform
        t = meta_time(r.get("發佈時間"))
        text = s(r.get("標題")) or s(r.get("說明"))
        sec = num(r.get("時間長度（秒）")) or 0
        if plat == "IG":
            likes, com, sh, sv = (num(r.get(c)) or 0 for c in ("按讚數", "留言數", "分享", "儲存次數"))
            views, reach, eng = num(r.get("瀏覽次數")), num(r.get("觸及人數")), likes + com + sh + sv
            follows = num(r.get("追蹤人數"))
        else:
            views, reach, eng = num(r.get("觀看次數")), num(r.get("瀏覽人數")), num(r.get("互動次數"))
            follows = num(r.get("淨追蹤者人數"))
        click_col = next((c for c in df.columns if "點擊" in str(c)), None)
        out.append(dict(key=key_of(link), platform=plat, link=link, text=text, title=first_line(text),
                        clicks=num(r.get(click_col)) if click_col else None,
                        date=t, kind=s(r.get("貼文類型")), sec=sec, views=views, reach=reach, eng=eng,
                        follows=follows, shares=num(r.get("分享")), saves=num(r.get("儲存次數")),
                        watch_hours=None, subs=None))
    return out


def yt_rows(df):
    df = df[df["內容"].fillna("").str.strip().ne("總計") & df["內容"].notna()]
    out = []
    for vid, g in df.groupby("內容"):
        r = g.iloc[-1]
        text = s(r.get("影片標題"))
        out.append(dict(key=f"yt:{vid}", platform="YT", link=f"https://www.youtube.com/watch?v={vid}", text=text,
                        title=first_line(text), date=yt_date(r.get("影片發布時間")), kind="YouTube",
                        sec=num(r.get("時間長度")) or 0,
                        views=sum(num(x) or 0 for x in g["觀看次數"]),
                        reach=None, eng=None, follows=sum(num(x) or 0 for x in g.get("訂閱人數", [])),
                        shares=None, saves=None,
                        watch_hours=round(sum(num(x) or 0 for x in g.get("觀看時間 (小時)", [])), 2),
                        subs=sum(num(x) or 0 for x in g.get("訂閱人數", [])),
                        months=sorted(set(g["月份"].dropna().astype(str)))))
    return out


def tiktok_rows(df):
    cols = {c.strip(): c for c in df.columns}
    pick = lambda *names: next((cols[n] for n in names if n in cols), None)
    c_link, c_text = pick("影片連結", "連結", "永久連結", "Video link"), pick("標題", "說明", "影片標題", "Video title")
    c_date, c_views = pick("發布時間", "發佈時間", "發布日期", "Post time"), pick("觀看次數", "觀看數", "Video views")
    out = []
    for _, r in df.iterrows():
        text = s(r.get(c_text)) if c_text else ""
        link = s(r.get(c_link)) if c_link else ""
        if not (text or link):
            continue
        d = None
        if c_date:
            raw = s(r.get(c_date))
            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M"):
                try:
                    d = datetime.strptime(raw, fmt).replace(tzinfo=TW); break
                except ValueError:
                    pass
        eng = sum(num(r.get(cols[c])) or 0 for c in ("按讚數", "留言數", "分享數", "讚", "留言", "分享") if c in cols)
        out.append(dict(key=key_of(link) or f"tt:{text[:40]}", platform="TikTok", link=link, text=text,
                        title=first_line(text), date=d, kind="TikTok", sec=0,
                        views=num(r.get(c_views)) if c_views else None, reach=None, eng=eng or None,
                        follows=None, shares=None, saves=None, watch_hours=None, subs=None))
    return out


def compile_rules(sheets):
    projects = []
    pj = sheets.get("建案清單")
    if pj is not None:
        for _, r in pj.iterrows():
            name = s(r.get("建案名稱"))
            if not name or "不是建案" in s(r.get("是否確認")):
                continue
            kws = [k.strip() for k in re.split(r"[｜|、,，]", s(r.get("比對關鍵字（用｜分隔）")) or name) if k.strip()]
            projects.append((name, kws, s(r.get("區域"))))
    projects.sort(key=lambda p: -max(len(k) for k in p[1]))
    promo, topics = DEFAULT_PROMO, dict(DEFAULT_TOPICS)
    rules = sheets.get("分類規則")
    if rules is not None:
        promo_kw = [s(r.get("關鍵字或條件")) for _, r in rules.iterrows() if s(r.get("規則")) == "判定為建案"]
        if promo_kw:
            promo = "|".join(k.replace("｜", "|") for k in promo_kw if k)
        custom = {s(r.get("說明")): s(r.get("關鍵字或條件")).replace("｜", "|")
                  for _, r in rules.iterrows() if s(r.get("規則")) == "主題" and s(r.get("說明"))}
        if custom:
            topics = custom
    fixes = {}
    fx = sheets.get("分類修正")
    if fx is not None:
        for _, r in fx.iterrows():
            if s(r.get("永久連結")):
                fixes[key_of(r.get("永久連結"))] = r
    return projects, promo, topics, fixes


def main():
    sheets = load_workbook()
    rows, sources = [], {}
    for name, df in sheets.items():
        n = name.strip()
        if re.match(r"^(FB|IG|Meta)[_\-]?\d{4}", n, re.I):
            got = meta_rows(df, "IG" if n.upper().startswith("IG") else "FB")
        elif n.startswith("YT"):
            got = yt_rows(df)
        elif n.lower().startswith("tiktok"):
            got = tiktok_rows(df)
        else:
            continue
        sources[n] = len(got)
        rows += got

    merged = {}
    for r in rows:  # 同一篇出現多次：保留後面工作表的版本
        merged[r["key"]] = r

    projects, promo, topics, fixes = compile_rules(sheets)
    short_clicks = {}
    sc = next((df for n, df in sheets.items() if n.strip().startswith("短網址")), None)
    if sc is not None:
        c_url = next((c for c in sc.columns if "網址" in str(c)), None)
        c_n = next((c for c in sc.columns if "點擊" in str(c)), None)
        if c_url and c_n:
            for _, r in sc.iterrows():
                code = s(r.get(c_url)).rstrip("/").split("/")[-1].lower()
                if code:
                    short_clicks[code] = short_clicks.get(code, 0) + (num(r.get(c_n)) or 0)
    med_reach = {}
    for plat in ("FB", "IG"):
        vals = sorted(r["reach"] for r in merged.values() if r["platform"] == plat and r["reach"])
        med_reach[plat] = vals[len(vals) // 2] if vals else None
    promo_re = re.compile(promo) if promo else None
    shortlink_re = re.compile(r"https?://(?:www\.)?fgrealty\.tw/[A-Za-z0-9]+")
    link_count = {}
    for r in merged.values():
        for l in dict.fromkeys(shortlink_re.findall(r["text"] or "")):
            k = l.rstrip("/").split("/")[-1].lower()
            link_count[k] = link_count.get(k, 0) + 1
    yes = lambda v: s(v) in ("是", "Y", "y", "yes", "TRUE", "True", "1", "V", "v")
    no = lambda v: s(v) in ("否", "N", "n", "no", "FALSE", "False", "0")
    posts = []
    for r in merged.values():
        text = r["text"]
        proj = next((n for n, kws, _ in projects if any(k in text for k in kws)), "")
        ctype = "建案" if proj or (promo_re and promo_re.search(text)) else "內容行銷"
        if ctype == "建案" and not proj:
            proj = "未辨識"
        topic = next((t for t, pat in topics.items() if pat and re.search(pat, text)), "其他") if ctype == "內容行銷" else "建案"
        ad = False
        if r["platform"] == "IG" and r["reach"] and (r["views"] or 0) / r["reach"] >= AD_IG_RATIO:
            ad = True
        mr = med_reach.get(r["platform"])
        if r["platform"] == "FB" and mr and (r["reach"] or 0) >= mr * AD_REACH_X:
            ad = True
        links = list(dict.fromkeys(shortlink_re.findall(text or "")))
        codes = [l.rstrip("/").split("/")[-1].lower() for l in links]
        # 同一個短網址出現在多篇貼文（例如共用的 LINE 連結）時無法分辨點擊來源，不計入
        sl_clicks = [short_clicks[c] for c in codes if c in short_clicks and link_count.get(c, 0) == 1]
        clicks = r.get("clicks")
        click_src = "匯出檔" if clicks is not None else None
        if clicks is None and sl_clicks:
            clicks, click_src = sum(sl_clicks), "短網址"
        ad_fix = None
        fx = fixes.get(r["key"])
        if fx is not None:
            if yes(fx.get("是否投廣告")):
                ad, ad_fix = True, True
            elif no(fx.get("是否投廣告")):
                ad, ad_fix = False, False
            ctype = s(fx.get("內容類型（內容行銷／建案）")) or ctype
            proj = s(fx.get("建案名稱")) or (proj if ctype == "建案" else "")
            topic = s(fx.get("主題")) or topic
        d = r["date"]
        posts.append({
            "id": r["key"], "platform": r["platform"], "link": r["link"], "title": r["title"],
            "date": d.strftime("%Y-%m-%d") if d else None, "kind": r["kind"],
            "format": fmt_of(r["kind"], r["sec"]), "sec": r["sec"],
            "type": ctype, "project": proj if ctype == "建案" else "", "topic": topic,
            "views": r["views"], "reach": r["reach"], "eng": r["eng"], "follows": r["follows"],
            "shares": r["shares"], "saves": r["saves"], "watch_hours": r["watch_hours"],
            "shortlink": links[0] if links else None, "shortlinks": links,
            "clicks": clicks, "click_src": click_src, "ad": ad, "ad_fix": ad_fix,
            "yt_months": r.get("months"),
        })
    posts.sort(key=lambda p: p["date"] or "", reverse=True)
    out = {
        "generated_at": datetime.now(timezone.utc).astimezone(TW).strftime("%Y-%m-%d %H:%M"),
        "sources": sources,
        "yt_months": sorted({m for p in posts for m in (p.get("yt_months") or [])}),
        "posts": posts,
    }
    os.makedirs("data", exist_ok=True)
    with open("data/posts.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"完成：{len(posts)} 篇，來源 {sources}")


if __name__ == "__main__":
    main()
