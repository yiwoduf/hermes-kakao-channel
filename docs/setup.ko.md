# 설치 안내

> 아직 정식 배포 전입니다. 승인 기능이 완성되기 전에는 개인 테스트용으로만 사용하세요.

## 준비물

- Hermes Agent 1.1.0 이상
- 본인 소유의 카카오톡 채널과 챗봇([챗봇 관리자센터](https://chatbot.kakao.com))
- 외부에서 접속할 수 있는 HTTPS 주소(Tailscale Funnel, Cloudflare Tunnel 등)

## 1. 플러그인 설정

`KAKAO_CHANNEL_SECRET`에 32자 이상의 무작위 값을 넣습니다. `openssl rand -hex 32`로 만들 수 있습니다.

| 이름 | 설명 |
|---|---|
| `KAKAO_CHANNEL_SECRET` | 필수. 카카오 스킬의 헤더값과 같아야 합니다 |
| `KAKAO_CHANNEL_ALLOWED_USERS` | 허용할 카카오 사용자 ID. 비어 있으면 아무도 쓸 수 없습니다 |
| `KAKAO_CHANNEL_PORT` | 기본값 8647 |

## 2. 외부 주소 연결

웹훅 경로만 공개합니다. Tailscale Funnel 예시:

```bash
tailscale funnel --bg --https=8443 --set-path /kakao http://127.0.0.1:8647/kakao
```

## 3. 카카오 설정

1. **스킬**을 만듭니다. URL은 `https://<주소>/kakao/skill`, 헤더 이름은 `X-Bridge-Secret`입니다.
2. **시나리오 > 폴백 블록**의 파라미터 설정에서 스킬을 고르고, 응답을 **스킬데이터 사용**으로 바꿉니다.
3. 오른쪽 위 `...` > **Callback 설정**을 켜고 대기 메시지를 적습니다.
4. 저장하고 **배포**합니다. 수정할 때마다 다시 배포해야 합니다.
5. 채널의 **검색 허용**은 끕니다. 챗봇을 연결하면 채널 공개는 끌 수 없습니다.

## 4. 본인 등록

채널에 메시지를 보내면 "비공개 봇입니다."라고 답하고, Hermes 로그에 등록되지 않은 사용자 ID가
남습니다. 그 ID를 `KAKAO_CHANNEL_ALLOWED_USERS`에 넣고 게이트웨이를 재시작합니다.

## 알아둘 점

- 대화 내용은 카카오 서버를 거칩니다. 비밀번호 같은 정보는 보내지 마세요.
- 봇이 먼저 메시지를 보낼 수 없습니다. 예약 작업 결과는 `답변 받기`를 보내면 받을 수 있습니다.
