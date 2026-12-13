# gongsa-autopost

신비한 공공사전 (@gong.gong.zip) 인스타 릴스 예약 게시.

- 예약은 로컬 검토 페이지의 '📅 예약 발행'이 넣는다: `schedule.json`에 한 줄, 영상은 릴리스 `v-<id>`의 `video.bin`(암호화).
- `scan` 워크플로가 30분마다 5시간 안에 올릴 예약을 `post` 워크플로로 넘기고, `post`가 예약 시각까지 기다렸다가 게시한다.
- 게시가 끝나면 릴리스(영상)는 지운다. 인스타 토큰은 저장소 비밀값 `IG_TOKEN`.
- 공개 저장소라서 영상(`video.bin`)과 캡션·커버(`schedule.json`의 `내용`)는 암호화돼 있다 (Fernet/AES). 열쇠는 비밀값 `POST_KEY`에만 있다.
- 인스타에 넘길 때만 풀린 영상을 릴리스에 `video.mp4`로 30초쯤 올려 인스타가 그 주소에서 가져가게 하고(video_url), 가져가면 바로 지운다. 영상을 직접 보내는 방식(rupload)은 400 오류가 잦아 마지막 시도에만 쓴다.
- 인사이트: `insights` 워크플로가 매일 한국 06:23에 계정 수치(팔로워·도달·조회)와 게시물별 수치(조회·도달·좋아요·저장·공유·평균 시청 시간)를 모아 `insights.bin`에 하루치씩 쌓는다 (POST_KEY로 암호화). 내 컴퓨터에서 `POST_KEY=... python insights.py show` 로 표를 보고, `--csv 파일.csv` 로 엑셀용 파일을 만든다. 토큰에 `instagram_manage_insights` 권한이 필요하다.
