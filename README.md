# docent

처음 보는 주제를 그림과 함께 한 장짜리 HTML로 설명하는 Claude Code 스킬입니다. 결론 한 줄과 요약 세 항목으로 시작합니다. 독자가 왜 알아야 하는지 설명하고, 단계마다 개념 하나와 그림 하나를 더합니다. 완성한 파일은 브라우저에서 직접 열 수 있습니다.

## 예시

| 주제 | 완성본 | 편집용 HTML | 밝은 화면 1280px | 어두운 화면 390px |
|---|---|---|---|---|
| Git 작업 폴더 | [Git worktree](examples/git-worktree.html) | [소스](examples/git-worktree-source.html) | [캡처](docs/screenshots/git-worktree-light-1280.png) | [캡처](docs/screenshots/git-worktree-dark-390.png) |
| 이름으로 서버 주소 찾기 | [DNS](examples/dns.html) | [소스](examples/dns-source.html) | [캡처](docs/screenshots/dns-light-1280.png) | [캡처](docs/screenshots/dns-dark-390.png) |
| 오타 수정 제안에서 병합까지 | [풀 리퀘스트](examples/pull-request.html) | [소스](examples/pull-request-source.html) | [캡처](docs/screenshots/pull-request-light-1280.png) | [캡처](docs/screenshots/pull-request-dark-390.png) |
| 지난 이자에 붙는 이자 | [복리](examples/compound-interest.html) | [소스](examples/compound-interest-source.html) | [캡처](docs/screenshots/compound-interest-light-1280.png) | [캡처](docs/screenshots/compound-interest-dark-390.png) |
| 브랜드 컨셉에서 일관된 화면까지 | [design-system-builder](examples/design-system-builder.html) | [소스](examples/design-system-builder-source.html) | [캡처](docs/screenshots/design-system-builder-light-1280.png) | [캡처](docs/screenshots/design-system-builder-dark-390.png) |

## 설치와 사용

Python 3.11 이상이 필요합니다. 저장소 루트에서 다음 명령을 실행합니다.

```sh
mkdir -p ~/.claude/skills/docent
cp SKILL.md LICENSE ~/.claude/skills/docent/
cp -R assets scripts ~/.claude/skills/docent/
```

Claude Code에 "도슨트로 브라우저가 사이트 주소를 찾는 과정을 처음 보는 사람에게 설명해 주세요"라고 요청합니다. 편집용 HTML을 직접 바꿀 때는 [SKILL.md](SKILL.md)의 문장 검사 목록으로 본문을 확인한 뒤 다음과 같이 빌드합니다.

```sh
python3 scripts/build_standalone.py examples/dns-source.html --stamp
python3 scripts/build_standalone.py examples/dns-source.html -o examples/dns.html
```

빌드 도구는 문장 추출과 윤문 반영 결과를 `~/.local/state/docent/quality-log.jsonl`에 기록합니다. 기록을 끄려면 `DOCENT_QUALITY_LOG=0`을 설정합니다.

## 렌더 검사

Bash, Node.js 22 이상, Playwright와 Chromium을 사용합니다. 저장소 루트에서 실행합니다. 복사한 스킬에서 검사할 때는 Playwright 설치 명령을 스킬 디렉터리에서 실행합니다.

```sh
npm install --no-save --no-package-lock playwright
npx playwright install chromium
bash scripts/render_matrix.sh examples/git-worktree.html examples/dns.html \
  examples/pull-request.html examples/compound-interest.html --out-dir render-matrix
```

Linux에서 Chromium에 필요한 시스템 패키지까지 설치하려면 `npx playwright install --with-deps chromium`을 실행합니다.

검사기는 `file://`로 HTML을 열고 320, 375, 390, 414, 768, 1024, 1280, 1440px에서 밝은 화면과 어두운 화면을 캡처합니다. 페이지마다 전체 높이 PNG 16장을 소리 없이 저장합니다. 경로는 `<출력 폴더>/<예시>-<테마>-<폭>.png`이며 기본 출력 폴더는 `render-matrix`입니다.

콘솔의 한 줄에 조합 하나의 측정 결과가 나옵니다.

- `overflowPx`는 문서가 화면 너비를 넘은 픽셀 수입니다.
- `smallText`는 실제 화면 크기가 13px 미만인 텍스트 조각 수입니다. 축소한 SVG의 글자도 포함합니다.
- `lowContrast`는 글자가 놓인 실제 배경과의 대비가 4.5:1 미만인 텍스트 조각 수입니다. 링크와 SVG의 글자도 포함합니다.
- `oversizedSvgText`는 화면에서 같은 단계의 제목보다 크게 보이는 SVG 텍스트 조각 수입니다.
- `clippedFigures`는 화면 또는 스크롤 영역에서 잘린 이미지와 SVG 수입니다. SVG 안에서 밖으로 벗어난 요소도 검사합니다.
- `emptyBlocks`는 숨겨졌거나 텍스트가 없는 제목 영역과 본문 구역 수입니다.

기준을 어긴 조합이 있으면 종료 코드 1, 도구를 실행하지 못하면 2를 돌려줍니다. README의 캡처 링크에 넣을 파일은 결과에서 `*-light-1280.png`와 `*-dark-390.png`를 골라 `docs/screenshots/`에 복사합니다.

## 출처와 라이선스

docent는 explainer-page에서 시작했습니다. 별도 시간 함수 시연 방식은 Fil의 HTML Demo를 참고했습니다. [Fil HTML Demo](https://fil.design/skills/html-demo)

저작자 표기는 dennis7676입니다. 사용 조건은 [MIT 라이선스](LICENSE)를 참조하십시오. 예시의 사실 근거는 각 HTML에 연결했습니다.

## English

docent is a Claude Code skill that explains an unfamiliar topic on a single HTML page. It starts with a one-sentence takeaway and a three-point summary. It explains why the topic matters, then introduces one concept and one illustration per step. Open the finished file directly in a browser.

### Examples

| Topic | Finished page | Editable HTML | Light at 1280px | Dark at 390px |
|---|---|---|---|---|
| Separate Git working directories | [Git worktree](examples/git-worktree.html) | [Source](examples/git-worktree-source.html) | [Screenshot](docs/screenshots/git-worktree-light-1280.png) | [Screenshot](docs/screenshots/git-worktree-dark-390.png) |
| Find a server address by name | [DNS](examples/dns.html) | [Source](examples/dns-source.html) | [Screenshot](docs/screenshots/dns-light-1280.png) | [Screenshot](docs/screenshots/dns-dark-390.png) |
| Propose a typo fix and get it merged | [Pull request](examples/pull-request.html) | [Source](examples/pull-request-source.html) | [Screenshot](docs/screenshots/pull-request-light-1280.png) | [Screenshot](docs/screenshots/pull-request-dark-390.png) |
| Earn interest on previous interest | [Compound interest](examples/compound-interest.html) | [Source](examples/compound-interest-source.html) | [Screenshot](docs/screenshots/compound-interest-light-1280.png) | [Screenshot](docs/screenshots/compound-interest-dark-390.png) |
| From one brand concept to consistent screens | [design-system-builder](examples/design-system-builder.html) | [Source](examples/design-system-builder-source.html) | [Screenshot](docs/screenshots/design-system-builder-light-1280.png) | [Screenshot](docs/screenshots/design-system-builder-dark-390.png) |

### Install and use

The builder requires Python 3.11 or newer. Run these commands from the repository root.

```sh
mkdir -p ~/.claude/skills/docent
cp SKILL.md LICENSE ~/.claude/skills/docent/
cp -R assets scripts ~/.claude/skills/docent/
```

Ask Claude Code, "Use docent to explain how a browser finds a website address to a beginner." To edit an example by hand, check the copy against [SKILL.md](SKILL.md) and rebuild it.

```sh
python3 scripts/build_standalone.py examples/dns-source.html --stamp
python3 scripts/build_standalone.py examples/dns-source.html -o examples/dns.html
```

The builder records text extraction and editing results in `~/.local/state/docent/quality-log.jsonl`. Set `DOCENT_QUALITY_LOG=0` to turn off logging.

### Check rendering

The checker uses Bash, Node.js 22 or newer, Playwright, and Chromium. Run these commands from the repository root. To use the checker from an installed copy of the skill, run the Playwright installation commands in the skill directory.

```sh
npm install --no-save --no-package-lock playwright
npx playwright install chromium
bash scripts/render_matrix.sh examples/git-worktree.html examples/dns.html \
  examples/pull-request.html examples/compound-interest.html --out-dir render-matrix
```

On Linux, `npx playwright install --with-deps chromium` also installs the required system packages.

The checker opens each page over `file://` and silently captures a full-page PNG in both light and dark at 320, 375, 390, 414, 768, 1024, 1280, and 1440px. Each page produces 16 captures named `<output directory>/<example>-<theme>-<width>.png`. The default output directory is `render-matrix`.

The console prints one result per combination.

- `overflowPx` counts pixels by which the document exceeds the viewport width.
- `smallText` counts text runs that render below 13px, including scaled SVG labels.
- `lowContrast` counts text runs below 4.5:1 against their rendered background, including links and SVG labels.
- `oversizedSvgText` counts SVG text runs that render larger than their step heading.
- `clippedFigures` counts images and SVGs clipped by the page or a scroll area. The check also looks for content outside an SVG's bounds.
- `emptyBlocks` counts headers and sections that are hidden or have no text.

Exit code 1 means at least one combination failed a check. Exit code 2 means the checker could not run. To fill the README screenshot links, copy the `*-light-1280.png` and `*-dark-390.png` results to `docs/screenshots/`.

### Sources and license

docent started as explainer-page. Fil's HTML Demo informed a separate study of time-based demos. [Fil HTML Demo](https://fil.design/skills/html-demo)

Copyright is attributed to dennis7676. See the [MIT license](LICENSE) for the terms of use. Each HTML example links to its factual sources.
