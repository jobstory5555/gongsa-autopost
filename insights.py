# 신비한 공공사전 (@gong.gong.zip) 인사이트 자동 수집
#   python insights.py collect   (insights.yml, 매일) 계정·게시물 수치를 모아 insights.bin 에 하루치로 쌓는다
#   python insights.py show      (내 컴퓨터에서) 쌓인 수치를 표로 본다. POST_KEY 가 있어야 풀린다
#       --csv 파일.csv           게시물별 최신 수치를 엑셀용 CSV 로 저장
# 공개 저장소라서 insights.bin 은 POST_KEY 로 암호화한다 (영상·캡션과 같은 열쇠).
import json, os, sys
from datetime import datetime, timedelta, timezone
import requests
from cryptography.fernet import Fernet

KST = timezone(timedelta(hours=9))
API = "https://graph.facebook.com/v23.0"
UID = "17841480397651633"          # @gong.gong.zip
EXPECT = "gong.gong.zip"
FILE = "insights.bin"
KEEP_DAYS = 400                     # 이보다 오래된 하루치는 버림 (파일 크기 관리)

# 게시물 수치 (릴스 기준). 안 되는 항목은 하나씩 다시 시도하고 건너뛴다
MEDIA_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
                 "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "follows", "profile_visits"]
# 계정 수치 (하루 단위)
ACCOUNT_TOTAL = ["views", "reach", "accounts_engaged", "total_interactions", "profile_links_taps", "follows_and_unfollows"]


def key():
    k = os.environ.get("POST_KEY", "").strip()
    if not k:
        sys.exit("POST_KEY 가 없습니다. (GitHub 비밀값 또는 내 컴퓨터 환경변수)")
    return Fernet(k.encode())


def load():
    if not os.path.exists(FILE):
        return []
    with open(FILE, "rb") as fh:
        return json.loads(key().decrypt(fh.read()))


def save(days):
    with open(FILE, "wb") as fh:
        fh.write(key().encrypt(json.dumps(days, ensure_ascii=False, separators=(",", ":")).encode()))


# ---------------- collect ----------------
class IGError(RuntimeError):
    pass


def ig(path, **params):
    params["access_token"] = os.environ["IG_TOKEN"]
    r = requests.get(f"{API}/{path}", params=params, timeout=(20, 90))
    j = r.json()
    if "error" in j:
        raise IGError(j["error"].get("message", str(j["error"])))
    return j


def metrics(path, names, errors, **extra):
    """여러 항목을 한 번에 묻고, 실패하면 하나씩 다시 물어 되는 것만 모은다."""
    def parse(j):
        out = {}
        for d in j.get("data", []):
            if "total_value" in d:
                out[d["name"]] = d["total_value"].get("value")
            elif d.get("values"):
                out[d["name"]] = d["values"][-1].get("value")
        return out
    try:
        return parse(ig(f"{path}/insights", metric=",".join(names), **extra))
    except IGError:
        out = {}
        for n in names:
            try:
                out.update(parse(ig(f"{path}/insights", metric=n, **extra)))
            except IGError as e:
                errors.setdefault(n, str(e)[:160])
        return out


def all_media():
    fields = "id,timestamp,media_type,media_product_type,permalink,caption,like_count,comments_count"
    j = ig(f"{UID}/media", fields=fields, limit=50)
    items = j.get("data", [])
    while j.get("paging", {}).get("next"):
        r = requests.get(j["paging"]["next"], timeout=(20, 90)).json()
        if "error" in r:
            break
        j = r
        items += j.get("data", [])
    return items


def collect():
    now = datetime.now(KST)
    user = ig(UID, fields="username,followers_count,follows_count,media_count")
    if user.get("username") != EXPECT:
        sys.exit(f"계정 불일치 @{user.get('username')}")
    errors = {}
    # 어제 하루 (한국 시간 0시~24시) 계정 수치
    end = now.replace(hour=0, minute=0, second=0, microsecond=0)
    since, until = int((end - timedelta(days=1)).timestamp()), int(end.timestamp())
    account = metrics(UID, ACCOUNT_TOTAL, errors, period="day", metric_type="total_value", since=since, until=until)
    account.update(metrics(UID, ["follower_count"], errors, period="day", since=since, until=until))  # 팔로워 100명 이상부터 나옴

    media = []
    for m in all_media():
        ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(KST)
        cap = (m.get("caption") or "").strip().splitlines()
        row = {"id": m["id"], "at": ts.strftime("%Y-%m-%d %H:%M"), "type": m.get("media_product_type") or m.get("media_type"),
               "title": cap[0][:40] if cap else "", "link": m.get("permalink", ""),
               "likes": m.get("like_count"), "comments": m.get("comments_count")}
        row.update(metrics(m["id"], MEDIA_METRICS, errors))
        media.append(row)

    day = {"date": (end - timedelta(days=1)).strftime("%Y-%m-%d"), "fetched": now.strftime("%Y-%m-%d %H:%M"),
           "followers": user.get("followers_count"), "following": user.get("follows_count"),
           "posts": user.get("media_count"), "account": account, "media": media, "errors": errors}
    days = [d for d in load() if d["date"] != day["date"]] + [day]
    days = sorted(days, key=lambda d: d["date"])[-KEEP_DAYS:]
    save(days)
    print(f"{day['date']} 저장: 팔로워 {day['followers']}, 게시물 {len(media)}개, 계정 수치 {account}")
    if errors:
        print("못 가져온 항목 (토큰 권한·팔로워 수·API 변경 때문일 수 있음):")
        for n, e in errors.items():
            print(f"  {n}: {e}")
    if media and not any(k in r for r in media for k in ("views", "reach")):
        sys.exit("게시물 조회수·도달을 하나도 못 가져왔습니다. 토큰에 instagram_manage_insights 권한이 있는지 확인하세요.")


# ---------------- show ----------------
def num(v):
    return "-" if v is None else (f"{v:,.1f}" if isinstance(v, float) else f"{v:,}")


def show(csv_path=None):
    days = load()
    if not days:
        return print("아직 쌓인 수치가 없습니다.")
    last = days[-1]
    print(f"\n■ 계정 (최근 {min(len(days), 14)}일) — 마지막 수집 {last['fetched']}")
    print(f"{'날짜':<11}{'팔로워':>8}{'증감':>6}{'도달':>9}{'조회':>9}{'반응계정':>8}")
    prev = None
    for d in days[-14:]:
        f = d.get("followers")
        diff = "" if prev is None or f is None else f"{f - prev:+d}"
        a = d.get("account", {})
        print(f"{d['date']:<11}{num(f):>8}{diff:>6}{num(a.get('reach')):>9}{num(a.get('views')):>9}{num(a.get('accounts_engaged')):>8}")
        prev = f

    # 게시물: 최신 수치 + 하루 전 대비 증가
    before = {m["id"]: m for m in days[-2]["media"]} if len(days) > 1 else {}
    rows = sorted(last["media"], key=lambda m: m["at"], reverse=True)
    print(f"\n■ 게시물 {len(rows)}개 (최신 수치, 괄호는 하루 새 증가)")
    print(f"{'게시':<17}{'조회':>12}{'도달':>8}{'좋아요':>7}{'저장':>6}{'공유':>6}{'평균시청':>8}  제목")
    for m in rows:
        b = before.get(m["id"], {})
        v = m.get("views")
        inc = f"({v - b['views']:+,})" if v is not None and b.get("views") is not None else ""
        watch = m.get("ig_reels_avg_watch_time")
        watch = f"{watch / 1000:.1f}초" if isinstance(watch, (int, float)) else "-"
        print(f"{m['at']:<17}{num(v):>7}{inc:>5}{num(m.get('reach')):>8}{num(m.get('likes')):>7}"
              f"{num(m.get('saved')):>6}{num(m.get('shares')):>6}{watch:>8}  {m['title']}")

    # 시간대·요일별 평균 조회 (게시 후 2일 넘은 것만: 아직 크는 중인 건 빼고 비교)
    cut = (datetime.now(KST) - timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    old = [m for m in rows if m["at"] <= cut and m.get("views") is not None]
    if len(old) >= 4:
        def avg(group):
            out = {}
            for m in old:
                out.setdefault(group(m), []).append(m["views"])
            return {k: sum(v) / len(v) for k, v in out.items()}, {k: len(v) for k, v in out.items()}
        wd = "월화수목금토일"
        for label, g in (("시간대", lambda m: f"{m['at'][11:13]}시"),
                         ("요일", lambda m: wd[datetime.strptime(m['at'][:10], '%Y-%m-%d').weekday()])):
            a, n = avg(g)
            print(f"\n■ {label}별 평균 조회 (게시 2일 지난 {len(old)}개)")
            for k in sorted(a, key=a.get, reverse=True):
                print(f"  {k:<5}{num(round(a[k])):>10}  ({n[k]}개)")

    if last.get("errors"):
        print("\n※ 못 가져온 항목:", ", ".join(last["errors"]))
    if csv_path:
        import csv
        cols = ["at", "type", "title", "views", "reach", "likes", "comments", "saved", "shares", "total_interactions",
                "ig_reels_avg_watch_time", "follows", "profile_visits", "link"]
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"\nCSV 저장: {csv_path}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "collect":
        collect()
    elif cmd == "show":
        show(sys.argv[sys.argv.index("--csv") + 1] if "--csv" in sys.argv else None)
    else:
        sys.exit(__doc__ or "사용법: python insights.py collect | show [--csv 파일.csv]")
