"""Loads the WoW addon's Bar.lua against a stand-in WoW API (tests/lua/mock_wow.lua).

Needs lupa (`uv pip install lupa`); skipped without it. It checks the addon's own logic
(bindings, paging, the paddle catch-alls), not that WoW accepts it: test in game too.
"""
from pathlib import Path

import pytest

lupa = pytest.importorskip("lupa")
ROOT = Path(__file__).parent.parent


@pytest.fixture
def wow():
    lua = lupa.LuaRuntime()
    lua.execute((ROOT / "tests" / "lua" / "mock_wow.lua").read_text())
    lua.execute((ROOT / "wow-addon" / "RideQuest" / "Bar.lua").read_text())
    lua.execute('fire("PLAYER_LOGIN")')
    return lua


def test_keys_are_bound_at_login(wow):
    binds = wow.eval("binds")
    assert binds["NUMPAD1"] == "RideQuestBarButton1"
    assert binds["F14"] == "RideQuestBarButton11"
    assert binds["F16"] == "STARTAUTORUN"
    assert binds["F17"] == "TARGETNEARESTENEMY"
    assert binds["NUMPADPLUS"] == "INTERACTTARGET"         # no window open: Interact
    assert binds["NUMPADMINUS"] == "RideQuestClearTarget"
    assert wow.eval("cvars.SoftTargetInteract") == "3"


def test_bar_follows_the_form_page(wow):
    wow.execute('RideQuestBar.fire("9")')                   # bear form
    assert wow.eval('RideQuestBarButton1:GetAttribute("action")') == 97
    assert wow.eval('RideQuestBarButton1:GetAttribute("actionpage")') == 9


def test_paddles_switch_to_the_open_window_and_back(wow):
    wow.execute("GossipFrame:Show(); runTimers()")
    assert wow.eval("binds")["NUMPADPLUS"] == "RideQuestAdvance"
    wow.execute("RideQuestAdvance.scripts.OnClick()")
    assert list(wow.eval("log").values()) == ["active 2"]   # the finished quest first

    wow.execute("GossipFrame:Hide(); QuestFrame:Show(); QuestFrameDetailPanel.shown = true; runTimers()")
    wow.execute("RideQuestAdvance.scripts.OnClick()")
    assert list(wow.eval("log").values())[-1] == "accept"

    wow.execute("RideQuestBackOut.scripts.OnClick(); runTimers()")
    assert not wow.eval("QuestFrame.shown")
    assert wow.eval("binds")["NUMPADPLUS"] == "INTERACTTARGET"
    assert wow.eval("binds")["NUMPAD1"] == "RideQuestBarButton1"  # the bar's keys untouched
