"""insta-count 엔진 — 인스타 게시물 숫자를 세는 작은 엔진 (파이썬 표준 라이브러리만 씀)

하는 일
  브라우저가 읽어 온 글자를 숫자로 바꾸고, 계정 평소의 몇 배인지 세고, 보고서를 만든다.
  인스타에는 접속하지 않는다. 읽기는 브라우저가, 세기는 이 파일이 한다.

명령
  python insta_count.py new
      지금 폴더(명령을 부른 곳) 아래 runs/[날짜-시각]/ 폴더를 만들고 그 위치를 한 줄로 낸다.
  python insta_count.py rank [런 폴더] [--ratio 3]
      런 폴더의 read.txt 를 읽어 ranked.json 을 쓰고, 배수가 높은 것부터 표로 보여 준다.
      --ratio : 튄 것으로 볼 배수(기본 3). 배수가 이 값 이상이면 "튐".
  python insta_count.py report [런 폴더] [--plain]
      런 폴더의 ranked.json 과 cards.json 을 읽어 report.html 한 장을 만들고 위치를 낸다.
      보고서는 넘겨 보는 슬라이드다(표지 · 한눈에 · 순위 막대 · 카드마다 한 장 · 공통 패턴 · 먼저 찍을 것 · 아이디어 · 전체 순위).
      → · 스페이스 다음 / ← 이전 / F 전체 화면 · 주소 끝 #3 = 3번째 장 · ?auto=4 = 4초마다 넘김.
      있으면 함께 읽는다(없으면 그 장만 빠진다): extra.json { niche, benchmarks, window, patterns, first } · ideas.json [ { title, kind, hook, how, ref } ]
      --plain : 예전 표 한 장 보고서(report-plain.html).

read.txt 의 꼴 (계정마다 되풀이, UTF-8)
  ACCOUNT: @아이디 | 게시물 … | 팔로워 …
  REELS:
  1 | 주소 | 조회 수 글자
  POSTS:
  1 | 주소 | 형식(사진 · 캐러셀 · 릴스) | 좋아요 글자 | 댓글 글자
  - 칸은 " | " 로 나눈다. 읽은 글자는 바꾸지 않고 그대로 적는다.
  - 못 읽은 칸은 "안 보임" 또는 "미확인"으로 적는다 (숫자 없음으로 남고 버려지지 않는다).
  - 빈 줄과 # 으로 시작하는 줄은 건너뛴다.

세는 규칙
  - 글자 → 숫자: "1.2만" → 12000 · "3,412" → 3412 · "조회수 856회" → 856 · "2.5K" → 2500
    (천 · 만 · 억 · K · M · B 를 안다). "안 보임" · "미확인"은 숫자 없음.
  - 계정마다 두 묶음으로 따로 센다: 릴스(reels)는 조회 수, 게시물(posts = 사진 + 캐러셀)은 좋아요.
    POSTS 에 든 릴스는 게시물 묶음에서 빼고 excluded 에 남긴다.
  - 평소 = 같은 계정 · 같은 묶음에서 자기 자신을 뺀 나머지 숫자의 중앙값.
    숫자가 5개보다 적은 묶음은 "평소를 못 잼"으로 남긴다.
  - 배수 = 숫자 ÷ 평소. 배수 >= --ratio 이면 outlier = true ("튐").

ranked.json 의 꼴 (rank 가 쓴다)
  {
    "run": 런 폴더, "made": 만든 시각, "ratio": 튐 기준 배수,
    "accounts": [ { "account", "header_raw", "posts_raw", "followers_raw",
                    "groups": { "reels": {"metric", "numbers", "measured"},
                                "posts": {"metric", "numbers", "measured"} } } ],
    "items": [ { "rank", "account", "group"("reels"|"posts"), "no", "url", "kind",
                 "metric", "raw"(읽은 글자 원문), "value", "comments_raw", "comments",
                 "baseline", "ratio", "outlier", "note" } ],      ← 배수 높은 순
    "excluded": [ { "account", "no", "url", "kind", "raw", "reason" } ],
    "skipped": [ { "line", "text", "reason" } ]
  }

cards.json 의 꼴 (분석 단계가 쓴다 · 목록)
  [ { "url", "account", "kind", "hook", "topic", "why", "angle", "pattern"(있으면),
      "evidence": [ "근거 1", "근거 2", … ] } ]

ideas.json 의 꼴 (전달하기가 쓴다 · 목록 · 있으면)
  [ { "title", "kind", "hook", "how", "ref" } ]
"""

import argparse
import datetime
import html
import io
import json
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIN_NUMBERS = 5
UNKNOWN_WORDS = ("안 보임", "안보임", "미확인")
UNIT = {"천": 1_000, "만": 10_000, "억": 100_000_000,
        "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
NUMBER_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(천|만|억|[KkMmBb](?![A-Za-z]))?")
GROUP_LABEL = {"reels": "릴스", "posts": "게시물"}
METRIC = {"reels": "조회 수", "posts": "좋아요"}


def _ensure_utf8_stdout():
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if getattr(stream, "encoding", "").lower().replace("-", "") == "utf8":
            continue
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
        else:
            setattr(sys, name, io.TextIOWrapper(stream.buffer, encoding="utf-8"))


def to_number(text):
    """읽은 글자를 숫자로. 못 읽은 칸이면 None."""
    if text is None:
        return None
    t = text.strip()
    if not t or any(w in t for w in UNKNOWN_WORDS):
        return None
    m = NUMBER_RE.search(t)
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    unit = m.group(2)
    if unit:
        value *= UNIT[unit.lower()]
    return int(round(value))


def is_reel(kind):
    k = (kind or "").lower()
    return "릴스" in k or "reel" in k


# ---------- new ----------

def cmd_new(_args):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run = Path.cwd() / "runs" / stamp
    n = 1
    while run.exists():
        n += 1
        run = Path.cwd() / "runs" / f"{stamp}-{n}"
    run.mkdir(parents=True)
    print(run)
    return 0


# ---------- rank ----------

def parse_read(path):
    accounts, skipped = [], []
    current, section = None, None
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        upper = s.upper()
        if upper.startswith("ACCOUNT:"):
            parts = [p.strip() for p in s.split(":", 1)[1].split("|")]
            current = {"account": parts[0], "header_raw": s,
                       "posts_raw": parts[1] if len(parts) > 1 else "",
                       "followers_raw": parts[2] if len(parts) > 2 else "",
                       "reels": [], "posts": []}
            accounts.append(current)
            section = None
            continue
        if upper.rstrip(":") in ("REELS", "POSTS"):
            section = upper.rstrip(":").lower()
            if current is None:
                skipped.append({"line": no, "text": s, "reason": "ACCOUNT 줄보다 먼저 나옴"})
            continue
        if current is None or section is None:
            skipped.append({"line": no, "text": s, "reason": "어느 계정 · 묶음인지 모름"})
            continue
        cells = [c.strip() for c in s.split("|")]
        if section == "reels":
            if len(cells) < 3:
                skipped.append({"line": no, "text": s, "reason": "REELS 줄은 칸이 3개여야 함"})
                continue
            current["reels"].append({"no": cells[0], "url": cells[1], "kind": "릴스",
                                     "raw": cells[2], "comments_raw": None})
        else:
            if len(cells) < 4:
                skipped.append({"line": no, "text": s, "reason": "POSTS 줄은 칸이 4~5개여야 함"})
                continue
            current["posts"].append({"no": cells[0], "url": cells[1], "kind": cells[2],
                                     "raw": cells[3],
                                     "comments_raw": cells[4] if len(cells) > 4 else None})
    return accounts, skipped


def measure_group(account, group, rows, threshold):
    values = [to_number(r["raw"]) for r in rows]
    numbers = [v for v in values if v is not None]
    measured = len(numbers) >= MIN_NUMBERS
    items = []
    for row, value in zip(rows, values):
        item = {"account": account, "group": group, "no": row["no"], "url": row["url"],
                "kind": row["kind"], "metric": METRIC[group], "raw": row["raw"], "value": value,
                "comments_raw": row["comments_raw"], "comments": to_number(row["comments_raw"]),
                "baseline": None, "ratio": None, "outlier": False, "note": ""}
        if not measured:
            item["note"] = f"평소를 못 잼(숫자 {len(numbers)}개)"
        elif value is None:
            item["note"] = "숫자 없음"
        else:
            others = list(numbers)
            others.remove(value)
            baseline = statistics.median(others)
            item["baseline"] = baseline
            if baseline > 0:
                item["ratio"] = round(value / baseline, 2)
                item["outlier"] = item["ratio"] >= threshold
            else:
                item["note"] = "평소가 0"
        items.append(item)
    summary = {"metric": METRIC[group], "numbers": len(numbers), "measured": measured}
    return items, summary


def fmt_num(v):
    if v is None:
        return "-"
    if isinstance(v, float) and not v.is_integer():
        return f"{v:,.1f}"
    return f"{int(v):,}"


def cmd_rank(args):
    run = Path(args.run).resolve()
    read = run / "read.txt"
    if not read.exists():
        print(f"read.txt 가 없다: {read}", file=sys.stderr)
        return 1
    accounts, skipped = parse_read(read)
    all_items, excluded, acc_out = [], [], []
    for acc in accounts:
        posts = []
        for row in acc["posts"]:
            if is_reel(row["kind"]):
                excluded.append({"account": acc["account"], "no": row["no"], "url": row["url"],
                                 "kind": row["kind"], "raw": row["raw"],
                                 "reason": "POSTS 에 든 릴스 — 게시물 묶음에서 뺌"})
            else:
                posts.append(row)
        groups = {}
        for group, rows in (("reels", acc["reels"]), ("posts", posts)):
            items, summary = measure_group(acc["account"], group, rows, args.ratio)
            all_items.extend(items)
            groups[group] = summary
        acc_out.append({"account": acc["account"], "header_raw": acc["header_raw"],
                        "posts_raw": acc["posts_raw"], "followers_raw": acc["followers_raw"],
                        "groups": groups})
    all_items.sort(key=lambda it: (it["ratio"] is None, -(it["ratio"] or 0)))
    for i, it in enumerate(all_items, 1):
        it["rank"] = i
    data = {"run": str(run), "made": datetime.datetime.now().isoformat(timespec="seconds"),
            "ratio": args.ratio, "accounts": acc_out, "items": all_items,
            "excluded": excluded, "skipped": skipped}
    out = run / "ranked.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"순위 ({len(all_items)}개 · 튐 기준 {args.ratio}배 이상)")
    print(f"{'순위':>4} | {'계정':<16} | {'묶음':<4} | {'형식':<4} | {'숫자':>9} | {'평소':>9} | {'배수':>6} | 튐 | 주소 / 메모")
    for it in all_items:
        mark = "★" if it["outlier"] else " "
        ratio = f"{it['ratio']:.2f}" if it["ratio"] is not None else "-"
        tail = it["url"] + (f"  ({it['note']})" if it["note"] else "")
        print(f"{it['rank']:>4} | {it['account']:<16} | {GROUP_LABEL[it['group']]:<4} | {it['kind']:<4} | "
              f"{fmt_num(it['value']):>9} | {fmt_num(it['baseline']):>9} | {ratio:>6} | {mark}  | {tail}")
    for acc in acc_out:
        for group, g in acc["groups"].items():
            if not g["measured"]:
                print(f"! {acc['account']} {GROUP_LABEL[group]}: 평소를 못 잼(숫자 {g['numbers']}개, {MIN_NUMBERS}개 필요)")
    if excluded:
        print(f"! 게시물 묶음에서 뺀 릴스 {len(excluded)}개")
    if skipped:
        print(f"! 읽지 못하고 건너뛴 줄 {len(skipped)}개 (ranked.json 의 skipped)")
    print(f"ranked.json: {out}")
    return 0


# ---------- report ----------

CSS = """
:root { --bg:#f6f5f1; --card:#fff; --ink:#1f1e1c; --sub:#6b6860; --line:#e3e0d8; --hot:#c8553d; --hot-soft:#fbe9e3; }
@media (prefers-color-scheme: dark) { :root { --bg:#191817; --card:#222120; --ink:#ecebe8; --sub:#a29f97; --line:#3a3835; --hot:#e9806a; --hot-soft:#3a2722; } }
* { box-sizing:border-box; }
body { margin:0; padding:24px 16px 48px; background:var(--bg); color:var(--ink);
       font-family:"Pretendard","Malgun Gothic","Apple SD Gothic Neo",system-ui,sans-serif; font-size:15px; line-height:1.55; }
.wrap { max-width:980px; margin:0 auto; }
h1 { font-size:22px; margin:0 0 4px; } h2 { font-size:17px; margin:28px 0 10px; }
.sub { color:var(--sub); font-size:13px; }
.box { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; margin-bottom:10px; }
.scroll { overflow-x:auto; }
table { width:100%; border-collapse:collapse; font-size:13.5px; font-variant-numeric:tabular-nums; }
th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); white-space:nowrap; }
th { color:var(--sub); font-weight:600; } td.num { text-align:right; }
tr.hot td { background:var(--hot-soft); }
.tag { display:inline-block; font-size:12px; padding:1px 8px; border-radius:99px; background:var(--hot); color:#fff; }
.card h3 { font-size:15.5px; margin:0 0 6px; } .card dl { margin:0; display:grid; grid-template-columns:5.5em 1fr; gap:4px 10px; }
.card dt { color:var(--sub); } .card dd { margin:0; } .card ul { margin:6px 0 0; padding-left:18px; }
a { color:inherit; }
"""


def link(url):
    u = html.escape(url or "")
    if u.startswith("http"):
        return f'<a href="{u}" target="_blank" rel="noopener">{u}</a>'
    return u


def cmd_report_plain(args):
    run = Path(args.run).resolve()
    ranked_path = run / "ranked.json"
    if not ranked_path.exists():
        print(f"ranked.json 이 없다 — 먼저 rank 를 돌린다: {ranked_path}", file=sys.stderr)
        return 1
    data = json.loads(ranked_path.read_text(encoding="utf-8"))
    cards_path = run / "cards.json"
    cards = json.loads(cards_path.read_text(encoding="utf-8")) if cards_path.exists() else None
    e = html.escape
    items = data["items"]
    hot = [it for it in items if it["outlier"]]

    def row(it):
        ratio = f"{it['ratio']:.2f}배" if it["ratio"] is not None else "-"
        cls = ' class="hot"' if it["outlier"] else ""
        return (f"<tr{cls}><td class=num>{it['rank']}</td><td>{e(it['account'])}</td>"
                f"<td>{GROUP_LABEL[it['group']]}</td><td>{e(it['kind'])}</td>"
                f"<td>{e(it['raw'])}</td><td class=num>{fmt_num(it['value'])}</td>"
                f"<td class=num>{fmt_num(it['baseline'])}</td><td class=num>{ratio}</td>"
                f"<td>{'<span class=tag>튐</span>' if it['outlier'] else ''} {e(it['note'])}</td>"
                f"<td>{link(it['url'])}</td></tr>")

    head = ("<tr><th>순위</th><th>계정</th><th>묶음</th><th>형식</th><th>읽은 글자</th>"
            "<th>숫자</th><th>평소</th><th>배수</th><th>표시</th><th>주소</th></tr>")
    parts = [f"<!doctype html><html lang=ko><head><meta charset=utf-8>"
             f"<meta name=viewport content='width=device-width, initial-scale=1'>"
             f"<title>인스타 튄 게시물 보고서</title><style>{CSS}</style></head><body><div class=wrap>",
             "<h1>인스타 튄 게시물 보고서</h1>",
             f"<p class=sub>런 {e(data['run'])} · 순위 {e(data['made'])} · 튐 기준 {data['ratio']}배 이상 · "
             f"릴스는 조회 수, 사진 · 캐러셀은 좋아요로 계정 평소(자기 뺀 중앙값)와 견줌</p>"]

    parts.append("<h2>계정</h2>")
    for acc in data["accounts"]:
        gs = " · ".join(
            f"{GROUP_LABEL[g]} {s['metric']} 숫자 {s['numbers']}개"
            + ("" if s["measured"] else " — <b>평소를 못 잼</b>")
            for g, s in acc["groups"].items())
        parts.append(f"<div class=box><b>{e(acc['account'])}</b> "
                     f"<span class=sub>{e(acc['posts_raw'])} · {e(acc['followers_raw'])}</span><br>"
                     f"<span class=sub>{gs}</span></div>")

    parts.append(f"<h2>튄 게시물 ({len(hot)}개)</h2>")
    if hot:
        parts.append(f"<div class='box scroll'><table>{head}{''.join(row(it) for it in hot)}</table></div>")
    else:
        parts.append("<div class=box>튐 기준을 넘은 게시물이 없다.</div>")

    parts.append("<h2>분석 카드</h2>")
    if cards is None:
        parts.append("<div class=box>cards.json 이 아직 없다.</div>")
    elif not cards:
        parts.append("<div class=box>카드가 없다.</div>")
    else:
        for c in cards:
            ev = "".join(f"<li>{e(str(x))}</li>" for x in c.get("evidence", []))
            parts.append(
                f"<div class='box card'><h3>{e(c.get('hook', ''))}</h3><dl>"
                f"<dt>계정</dt><dd>{e(c.get('account', ''))} · {e(c.get('kind', ''))}</dd>"
                f"<dt>주제</dt><dd>{e(c.get('topic', ''))}</dd>"
                f"<dt>왜 떴나</dt><dd>{e(c.get('why', ''))}</dd>"
                f"<dt>내 각도</dt><dd>{e(c.get('angle', ''))}</dd>"
                f"<dt>주소</dt><dd>{link(c.get('url', ''))}</dd></dl>"
                f"<ul>{ev}</ul></div>")

    parts.append(f"<h2>전체 순위 ({len(items)}개)</h2>")
    parts.append(f"<div class='box scroll'><table>{head}{''.join(row(it) for it in items)}</table></div>")
    if data.get("excluded"):
        lis = "".join(f"<li>{e(x['account'])} {e(x['no'])} · {link(x['url'])} — {e(x['reason'])}</li>"
                      for x in data["excluded"])
        parts.append(f"<h2>뺀 것</h2><div class=box><ul>{lis}</ul></div>")
    if data.get("skipped"):
        lis = "".join(f"<li>{x['line']}줄: {e(x['text'])} — {e(x['reason'])}</li>" for x in data["skipped"])
        parts.append(f"<h2>건너뛴 줄</h2><div class=box><ul>{lis}</ul></div>")
    parts.append("</div></body></html>")

    out = run / "report-plain.html"
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"report-plain.html: {out}")
    return 0


DECK_HTML = r'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { --ground:#f6f6f6; --card:#fff; --ink:#0a0a0b; --ink2:#555557; --mute:#9a9b9f; --line:#e7e7e9; --hi:#ffe04c;
  --blue:#1a87f7; --blueD:#0f62c4; --blueT:#eaf5fb; --green:#0fd0a4; --greenD:#0a9b7a; --greenT:#e4f8f3; --orange:#f15d04; --orangeD:#bd4703; --orangeT:#fbf1e8;
  --purple:#8c46f7; --purpleD:#6728d2; --purpleT:#f1eafe; --red:#ec0d3d; --redD:#b70a2f; --redT:#fae7eb; --inkT:#f1f1f2;
  --ease:cubic-bezier(.16,1,.3,1); }
* { box-sizing:border-box; margin:0; padding:0; }
html, body { width:100%; height:100%; background:var(--ground); overflow:hidden; }
body { font-family:"Noto Sans KR","Malgun Gothic",sans-serif; color:var(--ink); font-weight:700; letter-spacing:-.02em; word-break:keep-all; }
#stage { position:absolute; left:50%; top:50%; width:1920px; height:1080px; transform-origin:0 0; }
.slide { position:absolute; inset:0; visibility:hidden; }
.slide.on { visibility:visible; }
.mono { font-family:"Cascadia Mono",Consolas,monospace; letter-spacing:0; }
/* 들어오기 — 자리 · 크기만 감속 곡선 하나로 미끄러지고, 글 · 상태는 한 프레임에 찍힌다(director-new-release-4) */
.slide.on .in { animation:slideIn .8s var(--ease) both; animation-delay:var(--d,0s); }
.slide.on .pop { animation:stamp .01s linear both; animation-delay:var(--d,0s); }
.slide.on .kong { animation:hop .9s var(--ease) both; animation-delay:var(--d,0s); }
.slide.on .grow { animation:grow 1s var(--ease) both; animation-delay:var(--d,0s); }
@keyframes slideIn { from { transform:translateX(140px); opacity:0 } 1% { opacity:1 } to { transform:none; opacity:1 } }
@keyframes stamp { from { opacity:0 } to { opacity:1 } }
@keyframes hop { from { transform:translateY(160px) } to { transform:none } }
@keyframes grow { from { transform:scaleX(0) } to { transform:scaleX(1) } }
.card { position:absolute; background:var(--card); border-radius:36px; box-shadow:0 24px 60px rgba(10,10,11,.08), 0 2px 0 rgba(10,10,11,.03); overflow:hidden; }
.kong { position:absolute; width:150px; height:150px; }
.kong svg { width:100%; height:100%; display:block; }
.kicker { font-size:30px; color:var(--mute); display:flex; align-items:center; gap:14px; }
.kicker::before { content:""; width:18px; height:18px; border-radius:50%; background:var(--c,var(--blue)); }
.hi { background:linear-gradient(var(--hi),var(--hi)) no-repeat 0 78%/100% 46%; }
.pill { display:inline-flex; align-items:center; height:52px; padding:0 24px; border-radius:26px; font-size:26px; background:var(--inkT); color:var(--ink2); }
.pill.dark { background:var(--ink); color:#fff; }
/* 표지 */
.title h1 { position:absolute; left:150px; top:330px; font-size:128px; line-height:1.12; font-weight:900; letter-spacing:-.04em; }
.title .kicker { position:absolute; left:156px; top:250px; }
.title .tags { position:absolute; left:150px; top:650px; display:flex; gap:16px; flex-wrap:wrap; width:1400px; }
/* 요약 숫자 */
.tiles { position:absolute; left:150px; right:150px; top:300px; display:grid; grid-template-columns:repeat(3,1fr); gap:44px; }
.tile { position:relative; height:520px; border-radius:36px; padding:56px 52px; color:#fff; overflow:hidden; }
.tile .n { font-size:190px; line-height:1; font-weight:900; letter-spacing:-.05em; }
.tile .l { font-size:40px; margin-top:26px; opacity:.95; }
.tile .kong { right:26px; bottom:-14px; width:170px; height:170px; }
.h2 { position:absolute; left:150px; top:150px; font-size:64px; font-weight:900; letter-spacing:-.03em; }
.h2 small { font-size:34px; color:var(--mute); margin-left:18px; font-weight:700; }
/* 순위 막대 */
.bars { position:absolute; left:150px; right:150px; top:290px; display:flex; flex-direction:column; gap:22px; }
.bar { display:grid; grid-template-columns:150px 1fr 520px; align-items:center; gap:30px; height:92px; padding:0 34px; background:var(--card); border-radius:24px; box-shadow:0 10px 30px rgba(10,10,11,.05); }
.bar .x { font-size:46px; font-weight:900; }
.bar .track { height:26px; border-radius:13px; background:var(--inkT); overflow:hidden; }
.bar .fill { height:100%; border-radius:13px; transform-origin:0 50%; }
.bar .who { font-size:26px; color:var(--ink2); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.bar .who b { color:var(--ink); }
/* 카드 한 장 */
.post .left { position:absolute; left:150px; top:200px; width:560px; }
.post .big { font-size:210px; line-height:1; font-weight:900; letter-spacing:-.06em; }
.post .times { font-size:44px; margin-top:8px; }
.post .stats { margin-top:44px; display:flex; flex-direction:column; gap:18px; font-size:30px; color:var(--ink2); }
.post .stats div { display:flex; gap:20px; } .post .stats span:first-child { width:120px; color:var(--mute); }
.post .card { left:780px; top:100px; width:990px; height:880px; padding:48px 58px; }
.post .who { font-size:38px; font-weight:900; margin-bottom:20px; }
.sec { margin-bottom:18px; }
.sec .lab { display:inline-flex; height:36px; padding:0 16px; align-items:center; border-radius:18px; font-size:21px; color:#fff; margin-bottom:8px; }
.sec .txt { font-size:25px; line-height:1.5; color:var(--ink); font-weight:600; display:-webkit-box; -webkit-line-clamp:var(--lines,2); -webkit-box-orient:vertical; overflow:hidden; }
.post .kong { left:560px; top:800px; width:180px; height:180px; }
.ev { margin-top:30px; display:flex; gap:10px; flex-wrap:wrap; max-width:520px; }
.ev span { font-size:20px; padding:6px 14px; border-radius:14px; background:var(--inkT); color:var(--ink2); }
/* 목록(공통 패턴 · 먼저 찍을 것) */
.list { position:absolute; left:150px; right:150px; top:290px; display:flex; flex-direction:column; gap:26px; }
.li .t { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.li { display:grid; grid-template-columns:110px 1fr; align-items:start; padding:30px 40px; background:var(--card); border-radius:28px; box-shadow:0 10px 30px rgba(10,10,11,.05); }
.li .no { font-size:64px; font-weight:900; line-height:1; }
.li .t { font-size:32px; line-height:1.5; font-weight:700; }
/* 아이디어 */
.ideas { position:absolute; left:150px; right:150px; top:280px; display:grid; grid-template-columns:repeat(3,1fr); gap:40px; }
.idea { position:relative; height:640px; padding:44px 42px; border-radius:36px; background:var(--card); box-shadow:0 18px 44px rgba(10,10,11,.07); overflow:hidden; }
.idea .top { height:14px; border-radius:7px; margin-bottom:34px; }
.idea h3 { font-size:42px; line-height:1.32; font-weight:900; letter-spacing:-.03em; }
.idea .meta { margin-top:22px; display:flex; gap:10px; flex-wrap:wrap; }
.idea p { margin-top:26px; font-size:26px; line-height:1.55; color:var(--ink2); font-weight:600; }
.idea .kong { right:22px; bottom:-10px; width:130px; height:130px; }
/* 전체 순위 표 */
.tbl { position:absolute; left:150px; right:150px; top:270px; bottom:90px; overflow:hidden; background:var(--card); border-radius:28px; padding:24px 34px; }
.tbl table { width:100%; border-collapse:collapse; font-size:22px; }
.tbl th { text-align:left; color:var(--mute); font-weight:700; padding:10px 8px; border-bottom:2px solid var(--line); }
.tbl td { padding:10px 8px; border-bottom:1px solid var(--line); font-weight:600; color:var(--ink2); }
.tbl tr.hot td { color:var(--ink); font-weight:800; }
#dots { position:absolute; left:50%; bottom:40px; transform:translateX(-50%); display:flex; gap:12px; }
#dots i { width:12px; height:12px; border-radius:6px; background:#d6d6d9; } #dots i.on { width:36px; background:var(--ink); }
#hint { position:fixed; right:18px; bottom:14px; font-size:13px; color:#9a9b9f; font-weight:600; }
</style></head><body>
<div id="stage"></div><div id="hint">→ · 스페이스 다음 · ← 이전 · F 전체 화면</div>
<script>
const D = __DATA__;
const TONES = ['blue', 'purple', 'green', 'orange', 'red'];
const HATS = { blue: 'cone', green: 'beret', orange: 'top', purple: 'beanie', red: 'cap', ink: 'cone' };
const SIZE = { green: [1.08, .92], orange: [.94, 1.04], purple: [1.04, .96], red: [1, .98] };
const HAT = {
  cone: '<path d="M39 40 L56.5 7 Q60 1 63.5 7 L81 40 Q60 48 39 40 Z"/>',
  beret: '<path d="M33 37 C32 23 48 15 64 16 C81 17 91 27 88 36 C86 42 70 43 60 43 C48 43 34 43 33 37 Z"/><rect x="62" y="8" width="4.5" height="10" rx="2.2"/>',
  top: '<rect x="34" y="34" width="52" height="8" rx="4"/><rect x="43" y="6" width="34" height="32" rx="5"/>',
  beanie: '<path d="M37 42 C37 18 83 18 83 42 Z"/><circle cx="60" cy="19" r="7.5"/><rect x="35" y="35" width="50" height="9" rx="4.5"/>',
  cap: '<path d="M39 42 C39 20 81 20 81 42 Z"/><path d="M76 33 Q100 30 103 41 Q90 45 76 42 Z"/>' };
const BODY = 'M60 116 C28 116 12 98 12 76 C12 64 17 54 24 48 L21 30 Q20.5 23 27 26.5 L43 37 C48 35 54 34 60 34 C66 34 72 35 77 37 L93 26.5 Q99.5 23 99 30 L96 48 C103 54 108 64 108 76 C108 98 92 116 60 116 Z';
const v = (n) => getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim();
// 색 콩이 — director-new-release-4 의 콩이 가족(귀 달린 한 색 덩어리 + 색마다 다른 모자 + 알약 눈)
const kong = (tone) => { const [sx, sy] = SIZE[tone] || [1, 1], dy = (1 - sy) * 82, eye = (x) => `<rect x="${x - 4.5}" y="64" width="9" height="20" rx="4.5" transform="rotate(8 ${x} 74)"/>`;
  return `<svg viewBox="0 0 120 120"><g fill="${v(tone)}" transform="translate(60 116) scale(${sx} ${sy}) translate(-60 -116)"><path d="${BODY}"/></g><g fill="${v(tone + 'D') || v(tone)}" transform="translate(0 ${dy.toFixed(1)}) rotate(-9 60 40)">${HAT[HATS[tone]]}</g><g fill="#fff">${eye(47)}${eye(69)}</g></svg>` };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clean = (s) => esc(String(s ?? '').replace(/\s*\((?:[^()]*?(?:instagram_|aside_|내 정보|evidence|근거)[^()]*?)\)/g, '').trim());
const num = (n) => n == null ? '-' : n >= 1e8 ? +(n / 1e8).toFixed(1) + '억' : n >= 1e4 ? +(n / 1e4).toFixed(1) + '만' : n.toLocaleString('ko-KR');
const X = (r) => r == null ? '-' : '×' + (r >= 10 ? Math.round(r) : +r.toFixed(1));
const S = [], add = (cls, html, tone = 'blue') => S.push({ cls, html, tone });
let d = 0; const at = (dt) => `style="--d:${(d += dt).toFixed(2)}s"`, z = () => (d = 0);

// 1 표지
z(); add('title', `<div class="kicker pop" ${at(.05)} style="--c:var(--blue);--d:.05s">insta-finder 보고서 · ${esc(D.made || '')}</div>
  <h1 class="in" ${at(.1)}>평소보다<br><span class="hi">크게 터진</span> 게시물</h1>
  <div class="tags">${[D.niche, D.benchmarks && D.benchmarks.length ? '벤치마크 ' + D.benchmarks.length + '곳' : '', '기준 ' + D.ratio + '배 이상', D.window].filter(Boolean).map((t, i) => `<span class="pill in" style="--d:${.35 + i * .08}s">${esc(t)}</span>`).join('')}</div>
  ${['blue', 'orange', 'green', 'purple'].map((t, i) => `<div class="kong" style="left:${1180 + i * 150}px;top:${760 + (i % 2) * 40}px;--d:${.5 + i * .09}s">${kong(t)}</div>`).join('')}`);
// 2 요약 숫자
const hot = D.items.filter((x) => x.outlier), best = hot[0];
z(); add('sum', `<div class="h2 in" ${at(0)}>한눈에</div><div class="tiles">
  ${[[hot.length + '개', '평소보다 튄 게시물', 'orange'], [best ? X(best.ratio) : '-', '가장 크게 튄 배수', 'blue'], [(D.cards || []).length + '장', '근거를 붙인 카드', 'green']]
    .map(([n, l, t], i) => `<div class="tile in" style="background:var(--${t});--d:${.12 + i * .1}s"><div class="n">${n}</div><div class="l">${l}</div><div class="kong" style="--d:${.4 + i * .1}s">${kong(t === 'blue' ? 'purple' : t === 'orange' ? 'red' : 'blue')}</div></div>`).join('')}</div>`, 'orange');
// 3 순위 막대
if (hot.length) { const mx = Math.log(hot[0].ratio + 1);
  z(); add('rank', `<div class="h2 in">터진 게시물 <small>${hot.length}개 · 계정 평소의 몇 배</small></div><div class="bars">
  ${hot.slice(0, 6).map((x, i) => { const t = TONES[i % TONES.length]; return `<div class="bar in" style="--d:${.1 + i * .08}s"><div class="x" style="color:var(--${t})">${X(x.ratio)}</div>
    <div class="track"><div class="fill grow" style="background:var(--${t});width:${(Math.log(x.ratio + 1) / mx * 100).toFixed(1)}%;--d:${.3 + i * .08}s"></div></div>
    <div class="who"><b>${esc(x.account)}</b> · ${esc(x.kind)} · ${esc(x.raw || num(x.value))} <span style="color:var(--mute)">/ 평소 ${num(x.baseline)}</span></div></div>` }).join('')}</div>`, 'blue') }
// 4 카드마다 한 장
;(D.cards || []).forEach((c, i) => { const t = ['purple', 'green', 'orange', 'red', 'blue'][i % 5], it = D.items.find((x) => x.url === c.url) || {};
  const sec = (lab, txt, hi, lines = 2) => txt ? `<div class="sec pop" style="--d:${(d += .12).toFixed(2)}s;--lines:${lines}"><div class="lab" style="background:var(--${t})">${lab}</div><div class="txt">${hi ? '<span class="hi">' + clean(txt) + '</span>' : clean(txt)}</div></div>` : '';
  z(); add('post', `<div class="left"><div class="big in" style="color:var(--${t});--d:.05s">${X(it.ratio)}</div><div class="times pop" style="--d:.3s">평소의 ${it.ratio != null ? (+it.ratio.toFixed(2)) + '배' : '-'}</div>
    <div class="stats">${[['계정', c.account || it.account], ['형식', c.kind || it.kind], [it.metric || '숫자', it.raw || num(it.value)], ['평소', num(it.baseline)]].map(([k, val], j) => `<div class="pop" style="--d:${.4 + j * .08}s"><span>${esc(k)}</span><span>${esc(val ?? '-')}</span></div>`).join('')}</div>
    <div class="ev pop" style="--d:.8s">${(c.evidence || []).map((e) => `<span class="mono">근거 ${esc(e)}</span>`).join('')}</div></div>
    <div class="card in" style="--d:.12s"><div class="who">${esc(c.account || it.account || '')} ${esc(c.kind || '')}</div>${(d = .3, '')}
      ${sec('첫 훅', c.hook, false, 2)}${sec('왜 떴나', c.why, false, 4)}${sec('따라 할 패턴', c.pattern, false, 3)}${sec('내 계정 주제', c.topic, true, 1)}${sec('각도', c.angle, false, 3)}</div>
    <div class="kong" style="--d:.5s">${kong(t)}</div>`, t) });
// 5 공통 패턴 · 먼저 찍을 것
const listSlide = (title, arr, tone) => { if (!arr || !arr.length) return; z(); add('lst', `<div class="h2 in">${esc(title)}</div><div class="list">${arr.slice(0, 4).map((x, i) => `<div class="li in" style="--d:${.1 + i * .1}s"><div class="no" style="color:var(--${tone})">${i + 1}</div><div class="t">${clean(x)}</div></div>`).join('')}</div>`, tone) };
listSlide('공통 패턴', D.patterns, 'purple');
listSlide('먼저 찍을 것', D.first, 'orange');
// 6 내 계정용 아이디어
if (D.ideas && D.ideas.length) { z(); add('ide', `<div class="h2 in">내 계정용 아이디어 <small>${D.ideas.length}개</small></div><div class="ideas">${D.ideas.slice(0, 3).map((x, i) => { const t = ['orange', 'green', 'purple'][i]; return `<div class="idea in" style="--d:${.1 + i * .12}s"><div class="top" style="background:var(--${t})"></div><h3>${esc(x.title)}</h3>
  <div class="meta">${[x.kind, x.ref ? '참고 ' + x.ref : ''].filter(Boolean).map((m) => `<span class="pill">${esc(m)}</span>`).join('')}</div><p>${x.hook ? '<b style="color:var(--ink)">첫 훅</b> ' + clean(x.hook) + '<br>' : ''}${clean(x.how || '')}</p><div class="kong" style="--d:${.5 + i * .1}s">${kong(t)}</div></div>` }).join('')}</div>`, 'green') }
// 7 전체 순위(표)
z(); add('all', `<div class="h2 in">전체 순위 <small>${D.items.length}개 · 읽은 글자 그대로</small></div><div class="tbl in" style="--d:.1s"><table><tr><th>순위</th><th>계정</th><th>형식</th><th>읽은 글자</th><th>평소</th><th>배수</th></tr>
  ${D.items.slice(0, 14).map((x) => `<tr class="${x.outlier ? 'hot' : ''}"><td>${x.rank}</td><td>${esc(x.account)}</td><td>${esc(x.kind)}</td><td>${esc(x.raw)}</td><td>${num(x.baseline)}</td><td>${x.ratio != null ? X(x.ratio) : '-'}</td></tr>`).join('')}</table></div>`, 'ink');

// ── 그리기 · 넘기기 ──
const stage = document.getElementById('stage');
stage.innerHTML = S.map((s, i) => `<section class="slide ${s.cls}" data-i="${i}">${s.html}</section>`).join('') + `<div id="dots">${S.map(() => '<i></i>').join('')}</div>`;
const fit = () => { const k = Math.min(innerWidth / 1920, innerHeight / 1080); stage.style.transform = `translate(${-960 * k}px, ${-540 * k}px) scale(${k})` };
addEventListener('resize', fit); fit();
let cur = -1; const go = (i) => { i = Math.max(0, Math.min(S.length - 1, i)); if (i === cur) return; cur = i;
  stage.querySelectorAll('.slide').forEach((el, j) => { el.classList.remove('on'); if (j === i) { void el.offsetWidth; el.classList.add('on') } });
  stage.querySelectorAll('#dots i').forEach((el, j) => el.classList.toggle('on', j === i)); history.replaceState(null, '', '#' + (i + 1)) };
addEventListener('keydown', (e) => { if (['ArrowRight', 'PageDown', ' '].includes(e.key)) { e.preventDefault(); go(cur + 1) } else if (['ArrowLeft', 'PageUp'].includes(e.key)) go(cur - 1); else if (e.key === 'f' || e.key === 'F') document.documentElement.requestFullscreen?.() });
stage.addEventListener('click', () => go(cur + 1));
go((parseInt(location.hash.slice(1)) || 1) - 1);
const auto = parseFloat(new URLSearchParams(location.search).get('auto'));
if (auto > 0) setInterval(() => go(cur + 1 >= S.length ? 0 : cur + 1), auto * 1000);
window.__deck = { go, count: S.length };
</script></body></html>
'''


def cmd_report(args):
    """report.html — 넘겨 보는 슬라이드 보고서(색 콩이 · 기능마다 색 하나 · 찍히고 미끄러지는 등장). 그리기는 보고서 안의 스크립트가 한다."""
    if getattr(args, "plain", False):
        return cmd_report_plain(args)
    run = Path(args.run).resolve()
    ranked_path = run / "ranked.json"
    if not ranked_path.exists():
        print(f"ranked.json 이 없다 — 먼저 rank 를 돌린다: {ranked_path}", file=sys.stderr)
        return 1
    data = json.loads(ranked_path.read_text(encoding="utf-8"))

    def opt(name, default):
        p = run / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    extra = opt("extra.json", {})
    deck = {
        "made": data.get("made", ""), "ratio": data.get("ratio", 3),
        "items": [{k: it.get(k) for k in ("rank", "account", "group", "kind", "metric", "raw", "value",
                                          "baseline", "ratio", "outlier", "url")} for it in data["items"]],
        "cards": opt("cards.json", []), "ideas": opt("ideas.json", []),
        "niche": extra.get("niche", ""), "benchmarks": extra.get("benchmarks", [a["account"] for a in data.get("accounts", [])]),
        "window": extra.get("window", ""), "patterns": extra.get("patterns", []), "first": extra.get("first", []),
    }
    blob = json.dumps(deck, ensure_ascii=False).replace("</", "<\\/")
    out = run / "report.html"
    out.write_text(DECK_HTML.replace("__DATA__", blob).replace("__TITLE__", html.escape("인스타 튄 게시물 보고서")), encoding="utf-8")
    print(f"report.html: {out}  (넘겨 보는 슬라이드 · → 다음 · F 전체 화면)")
    return 0


def main():
    _ensure_utf8_stdout()
    p = argparse.ArgumentParser(description="insta-count 엔진 — 파일 맨 위 설명을 먼저 읽는다")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new", help="runs/[날짜-시각]/ 런 폴더를 만든다")
    r = sub.add_parser("rank", help="read.txt → ranked.json · 순위 표")
    r.add_argument("run")
    r.add_argument("--ratio", type=float, default=3.0, help="튄 것으로 볼 배수(기본 3)")
    rp = sub.add_parser("report", help="ranked.json + cards.json → report.html")
    rp.add_argument("run")
    rp.add_argument("--plain", action="store_true", help="예전 표 한 장 보고서(report-plain.html)")
    args = p.parse_args()
    return {"new": cmd_new, "rank": cmd_rank, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
