import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap
from urllib.parse import parse_qs, urlsplit
import wave

from jsonschema import Draft202012Validator, FormatChecker

from app.server import default_dashboard_state, validate_dashboard_state


ROOT = Path(__file__).resolve().parents[1]


def test_generic_defaults_preserve_custom_names_and_private_stager_compatibility():
    app = (ROOT / "web/app.js").read_text(encoding="utf-8")
    html = (ROOT / "web/index.html").read_text(encoding="utf-8")
    default = re.search(r'const DEFAULT_CHILD_NAME = "([^"\r\n]+)";', app)
    assert default and default[1] == "친구야"
    # The private stager accepts the public default with no legacy name list.
    assert "const defaults = { childName: DEFAULT_CHILD_NAME }" in app
    assert "bootstrapDashboard(now, { legacyDefaults: defaults })" in app
    assert "친구야" in html
    assert default_dashboard_state()["childName"] == "친구야"
    assert validate_dashboard_state({"childName": "사용자 호칭"})["childName"] == "사용자 호칭"
    script = f"""
      import assert from 'node:assert/strict';
      import {{migrateLegacyV1}} from {json.dumps((ROOT / 'web/routine_state.js').as_uri())};
      const day = '2026-11-21';
      const defaults = {{childName: {json.dumps(default[1])}}};
      for (const [name, expected] of [['우리 딸','친구야'], ['', '친구야'], ['사용자 호칭','사용자 호칭']]) {{
        const doc = migrateLegacyV1({{childName:name}}, null, null, day, defaults);
        assert.equal(doc.preferences.childName, expected);
        assert.equal(doc.afterSchoolSettings.childName, expected);
      }}
    """
    run = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, timeout=20)
    assert run.returncode == 0


def _assert_release_graph(web, release):
    html = (web / "index.html").read_text(encoding="utf-8")
    sw = (web / "sw.js").read_text(encoding="utf-8")
    assert f'name="family-dashboard-release" content="{release}"' in html
    assert f'const CACHE_VERSION = "{release}";' in sw
    cached = set(re.findall(r'^  "\./([^"?]+)",$', sw, re.MULTILINE))
    required = {
        "app.js", "assets.js", "media_store.js", "stamp-audio.js", "supplies.js",
        "routines.js", "routine_state.js", "routine_store.js", "routine_media.js",
        "routine_settings.js", "routine_weather.js", "after_school_view.js", "after_school_play.js", "local_state_sync.js",
        "styles.css", "after_school.css", "routine_settings.css", "word-pictures.png",
        "audio/stamp.wav", "audio/paper.wav", "audio/ready.wav", "audio/ready-3.wav",
        "word-voice.js", "audio/word-voice.wav",
    }
    required.update({"kidsnote_app_icon.svg", "manifest.json", "icon-192.png", "icon-512.png",
                     "fonts/PretendardVariable.woff2"})
    assert cached == required
    published = {path.relative_to(web).as_posix() for path in web.rglob("*") if path.is_file()}
    assert published == cached | {"index.html", "sw.js", "fonts/OFL-Pretendard.txt"}
    assert 'data-supplies-enabled="true"' not in html
    assert not re.search(r'<script[^>]+src="(?!\./)', html)
    assert f'url("./word-pictures.png?release={release}")' in (web / "after_school.css").read_text("utf-8")
    for asset in cached:
        assert (web / asset).is_file(), asset
    # Follow imports recursively, including re-exports and dynamic imports in nested modules.
    imports = re.compile(r'''(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)["']([^"']+)["']''')
    pending = [web / urlsplit(ref).path for ref in re.findall(
        r'<script\b[^>]*\btype="module"[^>]*\bsrc="(\./[^"\s]+)"', html
    )]
    assert pending, "No module entry points"
    visited = set()
    while pending:
        source = pending.pop().resolve()
        if source in visited:
            continue
        visited.add(source)
        assert source.is_relative_to(web.resolve()), source
        assert source.relative_to(web.resolve()).as_posix() in cached, source
        for specifier in imports.findall(source.read_text(encoding="utf-8")):
            if not specifier.startswith(("./", "../")):
                continue
            url = urlsplit(specifier)
            assert parse_qs(url.query) == {"release": [release]}, (source.name, specifier)
            target = (source.parent / url.path).resolve()
            assert target.is_file(), (source.name, specifier)
            pending.append(target)
    assert {path.name for path in visited} >= {name for name in required if name.endswith(".js")}
    for source in web.rglob("*"):
        if source.suffix not in {".html", ".css", ".js"}:
            continue
        text = source.read_text(encoding="utf-8")
        assert all(version == release for version in re.findall(r"[?&]release=([a-z0-9-]+)", text)), source
        assert not re.search(r"^(<<<<<<< |=======\s*$|>>>>>>> )", text, re.MULTILINE), source
    for ref in re.findall(r'''(?:src|href)=["'](\./[^"']+)["']''', html):
        url = urlsplit(ref)
        if Path(url.path).suffix in {".js", ".css"}:
            assert parse_qs(url.query) == {"release": [release]}, ref
            assert url.path.removeprefix("./") in cached, ref


def test_integrated_release_graph_and_pages_bundle_stamping_are_consistent(tmp_path):
    web = ROOT / "web"
    _assert_release_graph(web, "v43")
    workflow = (ROOT / ".github/workflows/deploy-pages.yml").read_text(encoding="utf-8")
    assert 'path: "_site"' in workflow
    assert 'text.replace(f"?release={template}", f"?release={release}")' in workflow
    assert '"tests/**"' in workflow and '"contracts/**"' in workflow
    # Exercise the actual CI stamping script against a disposable bundle, without deployment.
    script = re.search(r"python3 - <<'PY'\n(.*?)\n          PY", workflow, re.DOTALL)
    assert script, "Pages bundle preparation script is missing"
    shutil.copytree(web, tmp_path / "web")
    run = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script[1])], cwd=tmp_path,
        env={**os.environ, "GITHUB_SHA": "abcdef1234567890"}, capture_output=True, text=True, timeout=20,
    )
    assert run.returncode == 0, run.stderr
    _assert_release_graph(tmp_path / "_site", "sha-abcdef123456")


def test_word_voice_pack_covers_every_word_and_contains_only_complete_clips():
    web = ROOT / "web"
    deck = (web / "after_school_play.js").read_text(encoding="utf-8").split("const PICTURE_TILES")[0]
    words = set(re.findall(r'"[^"\n ]+ ([가-힣]+)"', deck))
    manifest = (web / "word-voice.js").read_text(encoding="utf-8")
    clips = re.findall(r'^  "([가-힣]+)": \[(\d+), (\d+)\],$', manifest, re.MULTILINE)
    rate = int(re.search(r"WORD_VOICE_RATE = (\d+);", manifest)[1])
    assert len(clips) == len(words) > 0
    assert {word for word, _, _ in clips} == words
    end = 0
    for _, start, length in clips:
        assert int(start) == end
        assert 0 < int(length) <= rate * 3
        end += int(length)
    with wave.open(str(web / "audio/word-voice.wav"), "rb") as source:
        assert (source.getframerate(), source.getnchannels(), source.getsampwidth()) == (rate, 1, 2)
        assert source.getnframes() == end
        assert len(source.readframes(end)) == end * 2


def test_canonical_public_response_variants_and_private_fields_are_bounded():
    schema = json.loads((ROOT / "contracts/api/supplies.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    ready = json.loads((ROOT / "tests/fixtures/supplies-today.json").read_text(encoding="utf-8"))
    validator.validate(ready)
    for state in ("EMPTY", "NEEDS_REVIEW", "AUTH_REQUIRED", "PENDING"):
        data = {**ready, "state": state, "items": [], "complete": state == "EMPTY"}
        if state != "EMPTY":
            data.update(checkedAt=None, publishedAt=None)
        validator.validate(data)
    data = {**ready, "state": "NEEDS_REVIEW", "items": [], "complete": False,
            "guardianConfirmation": {"source": "GUARDIAN", "sourceDate": ready["targetDate"]},
            "dailyAssessment": {"blockers": ["DAILY_CHECK_FAILED"], "documentIssues": {
                "unread": 0, "detailUnverified": 1, "attachmentUnverified": 0, "instructionsUnverified": 0}},
            "bulletins": [{"kind": "INFORMATION", "status": "REVIEW_REQUIRED", "date": None,
                           "title": "합성 안내", "detail": "", "sourceDate": ready["targetDate"]}]}
    validator.validate(data)
    for invalid in (
        {key: value for key, value in ready.items() if key != "evaluatedAt"},
        {**ready, "rawBody": "unsupported"},
        {**data, "guardianConfirmation": {"source": "OTHER", "sourceDate": ready["targetDate"]}},
        {**data, "dailyAssessment": {"blockers": ["UNKNOWN_CODE"], "documentIssues": data["dailyAssessment"]["documentIssues"]}},
    ):
        assert not validator.is_valid(invalid)
    invalid = copy.deepcopy(ready)
    invalid["items"][0]["originalUrl"] = "unsupported"
    assert not validator.is_valid(invalid)


def test_downstream_shell_overlay_anchors_remain_unique():
    """Guard exact single-match anchors required by downstream family shell stagers."""
    supplies = (ROOT / "web/supplies.js").read_text(encoding="utf-8")
    sw = (ROOT / "web/sw.js").read_text(encoding="utf-8")
    app = (ROOT / "web/app.js").read_text(encoding="utf-8")

    assert (
        'if (!suspended) pending = setTimeout(refresh, nextRefreshDelay());' in supplies
        or 'if (!suspended) pending = setTimeout(refresh, 30000);' in supplies
    )

    supplies_single_anchors = [
        '  const eventsByDate = new Map();\n  let current = null;\n  let mode = "checking";\n  let pending;\n  let suspended = false;',
        '    dialog.showModal();',
        '"decisionSchemaVersion"] : [];',
        '  const dialogGuidance = document.getElementById("kidsnote-guidance");',
        '    dialogGuidance.textContent = guidance;',
        '    const note = [checked, failure && "이전 확인 결과",',
        '  return data.items.every(',
        '  const list = document.getElementById("supplies-list");',
        '    const hasNotices = bulletins.length > 0;',
        '    const guidance = ',
        'function labelFor(data, mode) {',
        '    dialogGuidance.hidden = !guidance;',
        '  let displayedMonday;',
        '    weekDays.append(...dates.map(value => weekDayCell(value, data, notices.filter(row => row.date === value), activities)));',
        '    list.hidden = todayTitle.hidden = !hasItems;',
        '    section.append(textElement("strong", heading), textElement("small", audienceLabel(event)));\n    for (const label of labels) section.append(textElement("strong", label));',
        '        preparation.hidden = !hasItems && rows.length === 0;',
    ]
    for anchor in supplies_single_anchors:
        assert supplies.count(anchor) == 1, f"supplies.js anchor match count != 1 ({supplies.count(anchor)}): {anchor!r}"

    sw_single_anchors = [
        '  "./supplies.js",',
        'if (!html.includes(\'<meta name="family-dashboard-shell" content="2">\')) return online;',
        'else if (event.data === "family-dashboard-skip-waiting") void self.skipWaiting();',
    ]
    for anchor in sw_single_anchors:
        assert sw.count(anchor) == 1, f"sw.js anchor match count != 1 ({sw.count(anchor)}): {anchor!r}"

    app_single_anchors = [
        'visible && navigator.onLine ? deployedVersion(request.signal).catch(() => null) : null,',
        'if (installed) updateButton.hidden = installed === release;',
        'registration.addEventListener("updatefound", () => {',
        'if (installing.state === "redundant") void checkVersion();',
        'worker.addEventListener("controllerchange", () => {',
        'if (upgraded && !document.querySelector("dialog[open]")) {',
        'updateButton.addEventListener("click", async () => {',
    ]
    for anchor in app_single_anchors:
        assert app.count(anchor) == 1, f"app.js anchor match count != 1 ({app.count(anchor)}): {anchor!r}"
    # Guard against posting to the retiring controller on "installed" statechange, which can stall skipWaiting activation.
    assert 'installing.state === "installed"' not in app
    assert 'registration.waiting.postMessage("family-dashboard-skip-waiting")' in app

