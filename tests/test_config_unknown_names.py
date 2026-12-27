"""freefall 2760: a name in the config file that is no setting changed nothing,
and nothing said so (adapted from Freefall PR 2855)."""

import pytest

from openpa.config import Config, load_config


def load(tmp_path, monkeypatch, text):
    monkeypatch.delenv("OPENPA_PROVIDER", raising=False)
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


@pytest.mark.parametrize("text", ['planner = "lmstudio:m"\n', 'model = "lmstudio:m"\n', '[brain]\nprovider = "x:m"\n'])
def test_another_word_for_the_model_names_the_setting(tmp_path, monkeypatch, capsys, text):
    cfg = load(tmp_path, monkeypatch, text)
    err = capsys.readouterr().err
    assert cfg.provider == Config().provider
    assert "not an Open PA setting" in err and 'provider = "vendor:model"' in err and err.count("\n") == 1


def test_a_typing_mistake_names_the_setting(tmp_path, monkeypatch, capsys):
    load(tmp_path, monkeypatch, "max_turn = 9\n")
    assert "Did you mean max_turns?" in capsys.readouterr().err


def test_only_names_are_shown_and_never_raw(tmp_path, monkeypatch, capsys):
    names = "".join(f"zz{i} = 1\n" for i in range(40))
    load(tmp_path, monkeypatch, '"\\u001b[2Jx\\ny" = "made-up-value"\n' + names)
    err = capsys.readouterr().err
    assert "made-up-value" not in err and "\x1b" not in err
    assert err.count("\n") == 6 and "36 more" in err


def test_real_settings_say_nothing(tmp_path, monkeypatch, capsys):
    text = 'provider = "lmstudio:m"\nmax-turns = 9\n[keys]\nopenai = "MY_KEY"\n[ollama]\nthink = true\n'
    assert load(tmp_path, monkeypatch, text).max_turns == 9
    assert capsys.readouterr().err == ""
