"""Tests for scripts/messages.py and the language setting.

Run: python3 -m pytest tests  (or: uvx pytest tests)
Nothing here reads or writes the real ~/.baton or ~/.claude.
"""
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from messages import MESSAGES, NAMES, normalise  # noqa: E402

RESUME = os.path.join(ROOT, "scripts", "resume.py")
BATON = os.path.join(ROOT, "scripts", "baton.py")
FIELDS = re.compile(r"\{(\w*)\}")


def fields(text):
    return sorted(FIELDS.findall(text))


def test_every_language_has_every_message_with_the_same_placeholders():
    assert set(MESSAGES) == set(NAMES) and len(MESSAGES) == 17
    for lang, texts in MESSAGES.items():
        assert set(texts) == set(MESSAGES["en"]), lang
        for key, text in texts.items():
            assert fields(text) == fields(MESSAGES["en"][key]), (lang, key)
            assert text.format(path="~/x.md", hours=6, sentence="S", version="2.1.0", checks="c")  # no stray braces
            assert "–" not in text and "—" not in text, (lang, key)
        assert all(texts[k].startswith("🤝 baton") for k in ("taking", "expired", "unavailable", "guess", "broken")), lang


def test_names_appear_in_the_readme():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    for name in NAMES.values():
        assert name in readme, name


@pytest.mark.parametrize("value, code", [
    ("de", "de"), ("de_DE.UTF-8", "de"), ("de_AT", "de"), ("en_GB.UTF-8", "en"), ("EN", "en"),
    ("pt", "pt-BR"), ("pt_PT", "pt-BR"), ("pt-BR", "pt-BR"), ("zh_CN.UTF-8", "zh-Hans"), ("zh_TW", "zh-Hant"),
    ("zh-Hant-TW", "zh-Hant"), ("zh_HK", "zh-Hant"), ("zh", "zh-Hans"), ("ja_JP.eucJP", "ja"), ("tr_TR", "tr"),
    ("sr@latin", ""), ("C", ""), ("POSIX", ""), ("", ""), ("xx", ""), (None, ""), (3, ""),
])
def test_normalise(value, code):
    assert normalise(value) == code


def run(script, tmp, config, env=None, stdin=""):
    home = os.path.join(tmp, "baton")
    os.makedirs(home, exist_ok=True)
    if config is not None:
        with open(os.path.join(home, "config.json"), "w") as f:
            json.dump(config, f)
    e = {"HOME": tmp, "USERPROFILE": tmp, "PATH": os.environ.get("PATH", ""), "BATON_HOME": home,
         "CLAUDE_PID": "4242", "SYSTEMROOT": os.environ.get("SYSTEMROOT"),
         # A locale without encoding (it_IT) makes some Python builds fail at start; LC_CTYPE keeps
         # the encoding fixed and is not one of the variables baton reads for the language.
         "LC_CTYPE": "en_US.UTF-8", **(env or {})}
    e = {k: v for k, v in e.items() if v is not None}
    return subprocess.run([sys.executable, "-I", script, *([] if stdin else ["context"])], input=stdin,
                          capture_output=True, text=True, encoding="utf-8", env=e, timeout=30)


@pytest.mark.parametrize("config, env, lang", [
    ({}, {}, "en"),                                             # nothing set: English
    ({}, {"LANG": "ja_JP.UTF-8"}, "ja"),                        # the locale decides
    ({}, {"LANG": "de_DE.UTF-8", "LC_ALL": "C"}, "en"),         # LC_ALL wins, as in gettext
    ({}, {"LANG": "fr_FR", "LC_MESSAGES": "ko_KR"}, "ko"),
    ({"lang": "tr"}, {"LANG": "de_DE.UTF-8"}, "tr"),            # the setting beats the locale
    ({"lang": "zh_TW"}, {}, "zh-Hant"),
    ({"lang": "klingon"}, {"LANG": "it_IT"}, "it"),             # an unknown setting falls back to the locale
    ({"lang": 7}, {}, "en"),
])
def test_language_setting(tmp_path, config, env, lang):
    r = run(BATON, str(tmp_path), config, env)
    assert r.returncode == 0 and r.stderr == ""
    assert f"language of baton's messages: {lang} " in r.stdout
    assert MESSAGES[lang]["sentence"].format(path="FILE") in r.stdout


@pytest.mark.parametrize("lang", sorted(MESSAGES))
def test_resume_speaks_every_language(tmp_path, lang):
    folder = os.path.join(str(tmp_path), "baton", "handovers")
    os.makedirs(folder)
    handover = os.path.join(folder, "2026-12-21-0100-x.md")
    with open(handover, "w", encoding="utf-8") as f:
        f.write("# Handover: x\nStatus: open\n")
    os.makedirs(os.path.join(str(tmp_path), "baton", "waiting"))
    with open(os.path.join(str(tmp_path), "baton", "waiting", "4242.txt"), "w") as f:
        f.write(handover)
    r = run(RESUME, str(tmp_path), {"lang": lang, "folder": folder},
            stdin=json.dumps({"session_id": "s", "source": "clear", "hook_event_name": "SessionStart"}))
    out = json.loads(r.stdout)
    shown = "~/baton/handovers/2026-12-21-0100-x.md"
    assert out["systemMessage"] == MESSAGES[lang]["taking"].format(path=shown)
    assert MESSAGES[lang]["sentence"].format(path=shown) in out["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("env, lang", [
    ({"LANG": "de_DE.UTF-8", "LANGUAGE": "fr:de"}, "fr"),       # LANGUAGE first, as in gettext
    ({"LANG": "de_DE.UTF-8", "LANGUAGE": "xx:ja"}, "ja"),       # its first known entry
    ({"LANG": "C", "LANGUAGE": "fr"}, "en"),                    # ignored under the C locale
    ({"LANGUAGE": "fr"}, "en"),                                 # and without any locale
])
def test_language_variable(tmp_path, env, lang):
    r = run(BATON, str(tmp_path), {}, env)
    assert f"language of baton's messages: {lang} " in r.stdout


def test_locale_alone_keeps_status_words_and_dates_english(tmp_path):
    """Only lang de in the settings makes handovers and texts for Claude German."""
    folder = os.path.join(str(tmp_path), "baton", "handovers")
    os.makedirs(folder)
    handover = os.path.join(folder, "2026-12-21-0100-x.md")
    with open(handover, "w", encoding="utf-8") as f:
        f.write("# Handover: x\nStatus: open\n")
    r = run(BATON, str(tmp_path), {"folder": folder}, {"LANG": "de_DE.UTF-8"})
    assert "language of baton's messages: de " in r.stdout and "- Now: 20" in r.stdout   # ISO date
    home = os.path.join(str(tmp_path), "baton")
    e = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PATH": os.environ.get("PATH", ""),
         "BATON_HOME": home, "LANG": "de_DE.UTF-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT")}
    subprocess.run([sys.executable, "-I", BATON, "take", handover], env={k: v for k, v in e.items() if v},
                   capture_output=True, text=True, encoding="utf-8", timeout=30)
    with open(handover, encoding="utf-8") as f:
        assert "Status: taken, 20" in f.read()


def test_one_form_of_address_per_language():
    """fr, ru and uk speak to the user as the start sentence does (informal), never both ways."""
    formal = {"fr": ("vous", "envoyez"), "ru": ("вас", "отправьте"), "uk": ("вас", "надішліть")}
    for lang, words in formal.items():
        for text in MESSAGES[lang].values():
            assert not any(w in text for w in words), (lang, text)


@pytest.mark.parametrize("value, code", [("zh-TW-u-ca-roc", "zh-Hant"), ("zh-HK-u-nu-latn", "zh-Hant"),
                                         ("zh-Hans-TW", "zh-Hans"), ("zh-hantx", "zh-Hans")])
def test_normalise_bcp47(value, code):
    assert normalise(value) == code


def test_blank_locale_variable_falls_through(tmp_path):
    r = run(BATON, str(tmp_path), {}, {"LC_ALL": " ", "LANG": "de_DE.UTF-8"})
    assert "language of baton's messages: de " in r.stdout
