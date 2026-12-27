"""Free models whose company may keep and train on what is sent: asked only
after the user accepted exactly that (PRIVACY.md)."""

import json
from pathlib import Path

import pytest

from openpa import route_settings
from openpa.providers import get_provider, openrouter_free
from openpa.providers.openrouter import create
from test_routed_provider import CLICK, DONE, ai, run  # noqa: F401 (fixture)

ROOT = Path(__file__).resolve().parents[1]
TRAINING = {m.id for m in openrouter_free.models() if m.training}


def free(ai, tmp_path, *, accept=None, **values):  # noqa: F811
    cfg = ai.config(tmp_path, provider="routes:")
    s = route_settings.open_settings(cfg)
    s.change("openrouter", enabled=True, **values)
    ledger = route_settings.open_ledger(cfg)
    route = route_settings.one("openrouter", s.rows["openrouter"], cfg).route
    if accept is not None:
        ledger.accept(accept(route) if callable(accept) else route)
    return cfg, route, ledger


def policies(ai):  # noqa: F811
    return [(b["model"], b["provider"]["data_collection"]) for _, _, b in ai.posts]


def test_the_list_has_both_kinds():
    assert TRAINING and TRAINING != {m.id for m in openrouter_free.models()}


def test_nothing_is_sent_without_a_yes(ai, tmp_path):  # noqa: F811
    cfg, route, _ = free(ai, tmp_path)
    assert route.label.startswith(route_settings.TRAINING_LABEL)
    result, *_ = run(cfg)
    assert result.status != "done" and ai.posts == []


def test_a_yes_to_openrouter_alone_is_no_yes_to_training(ai, tmp_path):  # noqa: F811
    from dataclasses import replace

    cfg, route, ledger = free(
        ai, tmp_path, accept=lambda r: replace(r, label=r.label.replace(route_settings.TRAINING_LABEL, "OpenRouter"))
    )
    assert not ledger.accepted(route)
    run(cfg)
    assert ai.posts == []


def test_after_the_yes_only_the_marked_models_may_train(ai, tmp_path):  # noqa: F811
    from fake_ai import BUSY

    cfg, _, _ = free(ai, tmp_path, accept=True)
    ai.script = [BUSY, CLICK, DONE]
    result, *_ = run(cfg)
    assert result.status == "done"
    said = policies(ai)
    assert said[0][0] in TRAINING and said[1][0] not in TRAINING
    assert all(policy == ("allow" if model in TRAINING else "deny") for model, policy in said)


def test_turned_off_asks_again_and_never_asks_a_marked_model(ai, tmp_path):  # noqa: F811
    cfg, _, _ = free(ai, tmp_path, accept=True)
    route_settings.open_settings(cfg).change("openrouter", training=False)
    run(cfg)
    assert ai.posts == []  # who receives it changed, so the old yes is gone
    cfg, route, _ = free(ai, tmp_path, accept=True, training=False)
    assert "train" not in route.label
    ai.script = [CLICK, DONE]
    assert run(cfg)[0].status == "done"
    assert policies(ai) and all(p == "deny" and m not in TRAINING for m, p in policies(ai))


def test_a_paid_model_never_gets_the_permission(ai, tmp_path):  # noqa: F811
    cfg = ai.config(tmp_path)
    paid = create("anthropic/claude-haiku-5.5", cfg, training_ok=True)
    from openpa.providers.base import Message

    assert paid.payload([Message("user", "hi")], (), 10)["provider"] == {"data_collection": "deny"}
    row = {"enabled": True, "model": "anthropic/claude-haiku-5.5", "training": True}
    built = route_settings.one("openrouter", row, cfg)
    assert built.training is None and "train" not in built.route.label


def test_without_the_list_of_providers_it_is_never_allowed(ai, tmp_path):  # noqa: F811
    assert get_provider("openrouter:free", ai.config(tmp_path)).training_ok is False


@pytest.mark.parametrize("bad", ["yes", 1])
def test_only_true_or_false(ai, tmp_path, bad):  # noqa: F811
    with pytest.raises(ValueError):
        free(ai, tmp_path, training=bad)


def test_the_words_the_user_accepts_and_the_policy_say_the_same():
    label, warning = route_settings.TRAINING_LABEL, route_settings.TRAINING_WARNING
    assert "keep what you send" in label and "train their AI on it" in label
    assert "pictures of your screen" in warning and "can't take that back" in warning
    policy = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    for words in ("may keep what you send and train their AI on it", "You can't take back what was sent", "pictures"):
        assert words in policy
    assert "train AI on them" in (ROOT / "TERMS.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "protocol" / "openpa-protocol.v1.json").read_text(encoding="utf-8"))
    assert len(label) <= 300 and "training" in schema["$defs"]["ProvidersSet"]["properties"]
