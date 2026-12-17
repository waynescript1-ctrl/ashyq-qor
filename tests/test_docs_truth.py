"""The docs tell the truth (python -m tools docs) and promise nothing they cannot keep (python -m tools promises)."""

import re
import shutil
from pathlib import Path

import pytest

from tools import docs_check
from tools.__main__ import main as tools_main

ROOT = Path(__file__).resolve().parent.parent


def test_readme_commands_paths_links_and_numbers_are_true():
    assert docs_check.check_docs() == []


def test_every_tools_command_in_the_readme_exists():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    used = set(re.findall(r"python -m tools ([\w-]+)", readme))
    assert used and used <= docs_check.tool_commands()
    import tools.__main__ as cli

    for cmd in docs_check.tool_commands():
        assert re.search(rf"^\s*{cmd}\s", cli.__doc__, re.M), f"`{cmd}` missing from the tools help"


def _fake_repo(tmp_path: Path, readme: str) -> Path:
    for name in ("Makefile", "tools/__main__.py", "docs/numbers.json", ".gitignore"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "docs" / "OK.md").write_text("# Real heading\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    return tmp_path


def test_lies_in_a_readme_are_caught(tmp_path):
    root = _fake_repo(tmp_path, """# Title

```bash
python -m tools fly            # no such command
python -m core.nothing_here    # no such module
make teleport                  # no such target
```

See [the doc](docs/OK.md#real-heading), [a gone file](docs/GONE.md), [a bad anchor](docs/OK.md#fake),
[here](#title) and [nowhere](#nowhere). Code lives in `core/not_a_file.py`.
""")
    problems = "\n".join(docs_check.check_docs(root))
    for bit in ("tools fly", "core.nothing_here", "make teleport", "docs/GONE.md", "docs/OK.md#fake",
                "#nowhere", "core/not_a_file.py"):
        assert bit in problems
    assert "real-heading" not in problems and "#title" not in problems


def test_github_anchor_slugs():
    assert docs_check.slug("Try it in two minutes (offline, no Docker, no keys)") == \
        "try-it-in-two-minutes-offline-no-docker-no-keys"
    assert docs_check.slug("Қазақша") == "қазақша"
    assert docs_check.anchors("# A\n# A\n") == {"a", "a-1"}


# --- promises ---------------------------------------------------------------------------

def test_no_overclaims_in_docs_page_or_bot():
    assert docs_check.check_promises() == []


@pytest.mark.parametrize("text", [
    "Donations are fully anonymous.", "Your gift is untraceable.", "Privacy is guaranteed.", "We guarantee it.",
    "100% private by design.", "100 % anonymous", "Transfers cannot be traced.",
    "Пожертвования полностью анонимны.", "Платёж неотслеживаемый.", "Мы гарантируем тайну.", "100% конфиденциально",
    "Сыйлық толық анонимді.", "Біз кепілдік береміз.", "Төлем ізсіз өтеді.",
])
def test_overclaims_are_caught(text):
    assert docs_check.overclaims(text), text


@pytest.mark.parametrize("text", [
    'Never write "fully anonymous" or "untraceable" in the copy.',
    "Wording like `100% private` is banned.",
    "Мы не пишем «полностью анонимно» и «неотслеживаемо».",
    "This depends on the network's finality guarantees.",
    "The amount and memo are visible to everyone with the viewing key.",
    "A sentence that has to reject a claim: donations are not untraceable. <!-- promise-ok -->",
])
def test_quoted_examples_and_honest_text_pass(text):
    assert docs_check.overclaims(text) == []


def test_cli(capsys):
    assert tools_main(["promises"]) == 0
    assert "PASS: no overclaims" in capsys.readouterr().out
    assert tools_main(["docs"]) == 0
    assert "PASS:" in capsys.readouterr().out


def test_bot_says_memos_are_permanent_before_payment():
    from bot.texts import LANGS, T

    words = {"kk": "мәңгі", "ru": "навсегда", "en": "forever"}
    for key in ("request", "web_donate"):
        for lang in LANGS:
            assert words[lang] in T[key][lang], (key, lang)


def test_data_doc_says_the_chain_cannot_be_deleted():
    doc = (ROOT / "docs" / "DATA.md").read_text(encoding="utf-8")
    assert "permanent" in doc and "Cannot be deleted" in doc and "/forget" in doc
    for path in ("data/ashyq.sqlite", "data/bot.sqlite"):
        assert path in doc
