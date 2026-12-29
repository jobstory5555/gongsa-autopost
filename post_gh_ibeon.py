# 이번역은 인스타 예약 게시 - GitHub Actions에서 실행 (post_gh.py와 따로 돈다: 예약 목록·비밀값·워크플로가 다르다, 2026-12-30)
#   python post_gh.py scan          (scan.yml, 30분마다) 5시간 안에 올릴 예약을 post.yml로 넘김 · 3시간 넘게 늦은 건 '놓침'
#   python post_gh.py post <id>     (post.yml) 예약 시각까지 기다렸다가 게시. DRY=1이면 업로드·처리까지만 (시험)
# 예약 목록: schedule.json (검토 페이지가 올림). 영상: 릴리스 v-<id>의 video.bin (게시 후 지움)
# 공개 저장소라서 영상(video.bin)과 캡션·커버(schedule.json의 "내용")는 암호화돼 있다. 열쇠는 비밀값 POST_KEY에만 있다.
# 게시 순간에만 풀린 영상(video.mp4)을 30초쯤 올려 인스타가 가져가게 하고 바로 지운다.
import json, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
import requests

KST = timezone(timedelta(hours=9))
API = "https://graph.facebook.com/v23.0"
UID = os.environ.get("IG_UID", "")
EXPECT = os.environ.get("IG_USER", "")   # 이 이름이 아니면 올리지 않는다
REPO = os.environ["REPO"]
GH = os.environ["GH_TOKEN"]
IG = os.environ.get("IG_TOKEN", "")
KEY = os.environ.get("POST_KEY", "")
if IG.startswith("IG"):   # 인스타 로그인으로 만든 토큰은 주소가 다르다
    API = API.replace("graph.facebook.com", "graph.instagram.com")


def secret(it):
    """암호화된 내용(캡션·커버 초) 풀기"""
    from cryptography.fernet import Fernet
    return json.loads(Fernet(KEY.encode()).decrypt(it["내용"].encode()))
SCHED = "schedule_ibeon.json"
LATE = timedelta(hours=3)            # 이보다 늦으면 올리지 않음
WINDOW = timedelta(hours=5)          # 이만큼 앞서 post.yml을 띄워 기다리게 함 (작업 최대 6시간)


def now():
    return datetime.now(KST)


def say(*a):
    print(now().strftime("%H:%M:%S"), *a, flush=True)


def due(it):
    return datetime.strptime(it["시각"], "%Y-%m-%d %H:%M").replace(tzinfo=KST)


def stamp():
    return now().strftime("%m-%d %H:%M")


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout


def load():
    with open(SCHED, encoding="utf-8") as fh:
        return json.load(fh)


def change(msg, fn):
    """최신 schedule.json을 받아 fn(items)로 고치고 올린다. fn이 False면 아무것도 안 함. 충돌이면 다시."""
    for _ in range(6):
        git("fetch", "-q", "origin", "main")
        git("reset", "-q", "--hard", "origin/main")
        items = load()
        if not fn(items):
            return False
        with open(SCHED, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=1)
        git("add", SCHED)
        git("commit", "-q", "-m", msg)
        if subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], capture_output=True).returncode == 0:
            return True
        time.sleep(4)
    raise RuntimeError("schedule.json push 실패")


def set_item(pid, only_if=None, **kw):
    def fn(items):
        for it in items:
            if it["id"] == pid and (only_if is None or it["상태"] in only_if):
                it.update(kw)
                return True
        return False
    return change(f"{pid}: {kw.get('상태', '갱신')}", fn)


def gh(method, path, **kw):
    h = {"Authorization": f"Bearer {GH}", "Accept": "application/vnd.github+json"}
    h.update(kw.pop("headers", {}))
    return requests.request(method, f"https://api.github.com/repos/{REPO}{path}", headers=h, timeout=120, **kw)


def dispatch(pid):
    r = gh("POST", "/actions/workflows/post_ibeon.yml/dispatches", json={"ref": "main", "inputs": {"id": pid}})
    print("dispatch", pid, r.status_code, r.text[:200])
    return r.status_code == 204


# ---------------- scan ----------------
def scan():
    n = now()
    for it in load():
        if it["상태"] != "대기":
            continue
        d = due(it)
        if n - d > LATE:
            set_item(it["id"], ["대기"], 상태="놓침", 결과=f"{stamp()} 3시간 넘게 늦어 게시 안 함")
            continue
        if d - n > WINDOW:
            continue
        sent = it.get("dispatched")
        stale = sent and n - datetime.fromisoformat(sent) > timedelta(minutes=20) and n > d + timedelta(minutes=15)
        if not sent or stale:   # 아직 안 넘겼거나, 넘겼는데 시각이 한참 지나도 그대로면 다시 넘김 (게시 쪽에서 중복은 막음)
            if dispatch(it["id"]):
                set_item(it["id"], ["대기"], dispatched=n.isoformat(timespec="seconds"))


# ---------------- post ----------------
def ig(method, path, **params):
    params["access_token"] = IG
    r = requests.request(method, f"{API}/{path}", params=params, timeout=(20, 90))
    j = r.json()
    if "error" in j:
        raise RuntimeError(f"{path}: {j['error'].get('message', j['error'])}")
    return j


def download(pid):
    say("영상 내려받기")
    rel = gh("GET", f"/releases/tags/v-{pid}").json()
    asset = next(a for a in rel["assets"] if a["name"] == "video.bin")
    r = gh("GET", f"/releases/assets/{asset['id']}", headers={"Accept": "application/octet-stream"})
    r.raise_for_status()
    from cryptography.fernet import Fernet
    return rel["id"], Fernet(KEY.encode()).decrypt(r.content)


def cover_data(pid):
    """따로 만든 커버 그림 (릴리스의 cover.bin, 2026-12-30)"""
    rel = gh("GET", f"/releases/tags/v-{pid}").json()
    asset = next(a for a in rel["assets"] if a["name"] == "cover.bin")
    r = gh("GET", f"/releases/assets/{asset['id']}", headers={"Accept": "application/octet-stream"})
    r.raise_for_status()
    from cryptography.fernet import Fernet
    return Fernet(KEY.encode()).decrypt(r.content)


def temp_url(rid, data, name="video.mp4", mime="video/mp4"):
    """암호를 푼 영상을 릴리스에 잠깐 올려 인스타가 가져갈 주소를 만든다 → (자산 id, 주소). 가져가면 바로 지운다."""
    rel = gh("GET", f"/releases/{rid}").json()
    for a in rel["assets"]:
        if a["name"] == name:   # 앞선 시도에서 남은 것
            gh("DELETE", f"/releases/assets/{a['id']}")
    a = requests.post(rel["upload_url"].split("{")[0], params={"name": name}, data=data, timeout=(20, 300),
                      headers={"Authorization": f"Bearer {GH}", "Content-Type": mime}).json()
    r = gh("GET", f"/releases/assets/{a['id']}", headers={"Accept": "application/octet-stream"}, allow_redirects=False)
    if "Location" not in r.headers:
        gh("DELETE", f"/releases/assets/{a['id']}")
        raise RuntimeError(f"임시 주소 못 만듦 {r.status_code}")
    return a["id"], r.headers["Location"]


def upload(it, data, rid, way):
    """컨테이너 만들고 영상 넘기고 처리 끝날 때까지 기다림 → 컨테이너 id
    way="url": 임시 주소를 주면 인스타가 가져감 (2026-12-13 시험: 30초 안에 FINISHED)
    way="rupload": 영상을 직접 보냄 (400 ProcessingFailedError가 자주 나고 처리 중에서 안 넘어가는 일이 있어 마지막 수단)"""
    say("인스타 계정 확인")
    name = ig("GET", UID, fields="username")["username"]
    if not EXPECT or name != EXPECT or name == "gong.gong.zip":
        raise SystemExit(f"계정 불일치 @{name}")
    s = secret(it)
    opt = dict(media_type="REELS", caption=s["캡션"], thumb_offset=str(int(s["썸네일초"] * 1000)), share_to_feed="true")
    if s.get("AI표시"):   # 인스타 AI 사용 표시 (예약 창 체크칸, 2026-12-30)
        opt["is_ai_generated"] = "true"
        say("AI 표시 켬")
    aid = pic = None
    try:
        if s.get("커버그림"):   # 커버 그림이 있으면 '몇 초 장면' 대신 그 그림을 쓴다 (둘 다 주면 인스타가 cover_url을 씀)
            pic, opt["cover_url"] = temp_url(rid, cover_data(it["id"]), "cover.jpg", "image/jpeg")
            opt.pop("thumb_offset")
            say("커버 그림 주소 준비")
        if way == "url":
            aid, url = temp_url(rid, data)
            cid = ig("POST", f"{UID}/media", video_url=url, **opt)["id"]
            say("컨테이너", cid, "← 인스타가 임시 주소에서 영상 가져가는 중", len(data) // 1024, "KB")
        else:
            c = ig("POST", f"{UID}/media", upload_type="resumable", **opt)
            cid = c["id"]
            uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v23.0/{cid}"
            say("컨테이너", cid, "→ 영상 직접 올리기", len(data) // 1024, "KB")
            try:
                r = requests.post(uri, data=data, timeout=(20, 180),
                                  headers={"Authorization": f"OAuth {IG}", "offset": "0", "file_size": str(len(data))})
                say("rupload 응답", r.status_code, r.text[:200])   # 400이어도 실제로는 올라가는 경우가 있어 상태로 판단
            except requests.exceptions.RequestException as e:
                say("rupload 응답 없음 (상태로 확인):", type(e).__name__)
        for k in range(60):
            st = ig("GET", cid, fields="status_code")["status_code"]
            if k % 6 == 0 or st != "IN_PROGRESS":
                say("처리 상태", st)
            if st == "FINISHED":
                return cid
            if st in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"처리 실패 {st}")
            time.sleep(5)
        raise RuntimeError("처리 시간 초과 (5분)")
    finally:
        if aid:   # 풀린 영상은 인스타가 가져가자마자(또는 실패하면 바로) 지운다
            gh("DELETE", f"/releases/assets/{aid}")
            say("임시 주소 지움")
        if pic:
            gh("DELETE", f"/releases/assets/{pic}")


def post(pid, dry):
    it = next((i for i in load() if i["id"] == pid), None)
    if not it or it["상태"] != "대기":
        return print("대기 상태가 아님:", it and it["상태"])
    wait = (due(it) - now()).total_seconds()
    if wait > 0 and not dry:
        print(f"{wait / 60:.1f}분 기다림 → {it['시각']}")
        time.sleep(wait)
    if now() - due(it) > LATE and not dry:
        return set_item(pid, ["대기"], 상태="놓침", 결과=f"{stamp()} 3시간 넘게 늦어 게시 안 함")
    # 잠금: 다른 실행이 먼저 집었으면 여기서 멈춘다 (중복 게시 방지)
    if not set_item(pid, ["대기"], 상태="게시 중", 결과=f"{stamp()} 업로드 시작"):
        return print("이미 다른 실행이 처리 중")
    rid, data = download(pid)
    it = next(i for i in load() if i["id"] == pid)
    cid, err = None, ""
    for attempt, way in enumerate(("url", "url", "rupload")):
        try:
            cid = upload(it, data, rid, way)
            break
        except SystemExit:
            raise
        except Exception as e:
            err = str(e)[:200]
            say(f"{attempt + 1}번째 실패: {err}")
            if attempt < 2:
                time.sleep(60)
    if not cid:
        return set_item(pid, 상태="실패", 결과=f"{stamp()} 업로드 실패: {err}")
    if dry:
        set_item(pid, 상태="시험 완료", 결과=f"{stamp()} 업로드·처리 성공 (게시 안 함, 컨테이너 {cid})")
    else:
        try:
            mid = ig("POST", f"{UID}/media_publish", creation_id=cid)["id"]
        except Exception as e:   # 게시 단계 오류는 실제로 올라갔을 수 있어 다시 시도하지 않음
            return set_item(pid, 상태="실패", 결과=f"{stamp()} 게시 단계 오류 (앱에서 올라갔는지 확인): {str(e)[:150]}")
        link = ig("GET", mid, fields="permalink").get("permalink", "")
        set_item(pid, 상태="게시 완료", 결과=f"{stamp()} 게시 완료", media_id=mid, 링크=link)
    gh("DELETE", f"/releases/{rid}")                  # 영상은 게시 후 지운다
    gh("DELETE", f"/git/refs/tags/v-{pid}")


if __name__ == "__main__":
    git("config", "user.name", "ibeon-bot")
    git("config", "user.email", "ibeon-bot@users.noreply.github.com")
    if sys.argv[1] == "scan":
        scan()
    else:
        pid = os.environ.get("POST_ID", "")
        if not re.fullmatch(r"p\d{14}", pid):
            sys.exit("잘못된 id")
        post(pid, os.environ.get("DRY") == "1")
