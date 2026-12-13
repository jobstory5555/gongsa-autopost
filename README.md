# gongsa-autopost

신비한 공공사전 (@gong.gong.zip) 인스타 릴스 예약 게시.

- 예약은 로컬 검토 페이지의 '📅 예약 발행'이 넣는다: `schedule.json`에 한 줄, 영상은 릴리스 `v-<id>`의 `video.bin`(암호화).
- `scan` 워크플로가 30분마다 5시간 안에 올릴 예약을 `post` 워크플로로 넘기고, `post`가 예약 시각까지 기다렸다가 게시한다.
- 게시가 끝나면 릴리스(영상)는 지운다. 인스타 토큰은 저장소 비밀값 `IG_TOKEN`.
- 공개 저장소라서 영상(`video.bin`)과 캡션·커버(`schedule.json`의 `내용`)는 암호화돼 있다 (Fernet/AES). 열쇠는 비밀값 `POST_KEY`에만 있다.
