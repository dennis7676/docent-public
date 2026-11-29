# docent

처음 보는 주제를 한 장짜리 HTML로 설명하는 Claude Code 스킬입니다. 맨 위에서 결론 한 줄과 요약 세 줄을 읽을 수 있습니다. 이어지는 단계는 앞에서 배운 내용에 새 개념을 하나씩 더합니다.

[Git worktree 예시](examples/git-worktree.html) · [라이트 1280px](examples/git-worktree-light-1280.png) · [다크 400px](examples/git-worktree-dark-400.png)

## 설치

받은 저장소의 루트에서 아래 명령을 실행합니다. Python 3.11 이상이 필요합니다. 화면 자동 검사는 Playwright CLI와 Chromium을 사용합니다.

```bash
mkdir -p ~/.claude/skills/docent
cp SKILL.md LICENSE ~/.claude/skills/docent/
cp -R assets scripts ~/.claude/skills/docent/
```

Claude Code에서 "도슨트로 Git worktree를 처음 보는 사람에게 설명해 주세요"라고 요청합니다. 이어서 완성된 HTML을 브라우저에서 엽니다. 예시의 [편집용 HTML](examples/git-worktree-source.html)도 내려받아 주제와 그림을 바꿀 수 있습니다.

스크립트는 윤문과 화면 검사 결과를 기본적으로 `~/.local/state/docent/quality-log.jsonl`에 기록합니다. 기록을 끄려면 `DOCENT_QUALITY_LOG=0`을 설정합니다.

## 출처와 라이선스

docent는 2026년 8월에 작성된 explainer-page에서 시작했습니다. 이후 별도 참고 자료에 Fil의 시간 함수 시연 방식이 반영됐습니다. 이 배포판에는 요약과 단계별 그림을 담은 정적 설명 페이지 기능이 들어 있습니다. [Fil HTML Demo](https://fil.design/skills/html-demo)

docent의 저작권 표기와 사용 조건은 [MIT 라이선스](LICENSE)를 참조하십시오.

## English

docent is a Claude Code skill for making a single HTML page about an unfamiliar topic. It opens with a one-sentence takeaway and a three-item summary. Each step adds one concept and one illustration.

[Git worktree example](examples/git-worktree.html) · [Light at 1280px](examples/git-worktree-light-1280.png) · [Dark at 400px](examples/git-worktree-dark-400.png)

### Installation

The builder requires Python 3.11 or newer. Automated screenshots use Playwright CLI and Chromium. Run these commands from the repository root.

```bash
mkdir -p ~/.claude/skills/docent
cp SKILL.md LICENSE ~/.claude/skills/docent/
cp -R assets scripts ~/.claude/skills/docent/
```

Ask Claude Code, "Use docent to explain Git worktree to a beginner." Open the finished HTML in your browser, or adapt the [editable example](examples/git-worktree-source.html).

The scripts store editing and rendering metrics locally at `~/.local/state/docent/quality-log.jsonl`. Set `DOCENT_QUALITY_LOG=0` to turn off logging.

docent started as explainer-page in August 2026. A later reference explored the timing model from Fil's HTML Demo. This distribution focuses on static explanations with summaries and illustrated steps. [Fil HTML Demo](https://fil.design/skills/html-demo)

See the [MIT license](LICENSE) for copyright and terms of use.
