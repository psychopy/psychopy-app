from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    # PsychoPy reads preferences on import and saves recent files on quit.
    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as env:
        env.setenv("APPDATA", str(home))
        env.setenv("HOME", str(home))
        from psychopy import prefs
        from psychopy_app._psychopyApp import PsychoPyApp

        assert Path(prefs.paths["userPrefsDir"]).is_relative_to(home)
        instance = PsychoPyApp(showSplash=False, testMode=True, safeMode=False)
        yield instance
        instance.quit()


def test_app_launch(app):
    app.showBuilder()
    app.showRunner()
    app.showCoder()


@pytest.mark.parametrize("show, method, suffix", [
    ("showCoder", "setCurrentDoc", ".py"),
    ("showBuilder", "fileOpen", ".psyexp"),
])
def test_open_recent(app, show, method, suffix, tmp_path, monkeypatch):
    frame = getattr(app, show)()
    history = frame.fileHistory
    menu = frame.recentFilesMenu
    opened = []
    monkeypatch.setattr(frame, method, lambda filename: opened.append(filename))

    # The binding is made before the history fills up.
    assert history.GetCount() == 0
    paths = [str(tmp_path / f"file{i}{suffix}") for i in range(11)]
    for path in paths[:10]:
        history.AddFileToHistory(path)

    def select(index):
        target = history.GetHistoryFile(index)
        opened.clear()
        frame.ProcessCommand(menu.GetMenuItems()[index].GetId())
        assert opened == [target]
        assert history.GetHistoryFile(0) == target

    assert menu.GetMenuItemCount() == 10
    for index in (0, 8, 9):
        select(index)

    previous_ninth = history.GetHistoryFile(8)
    history.AddFileToHistory(paths[10])
    assert menu.GetMenuItemCount() == history.GetCount() == 10
    assert history.GetHistoryFile(9) == previous_ninth
    select(9)


STAIRCASE = "staircase"
INTERLEAVED = "interleaved staircases"
HANDLERS = {"random": "TrialHandler", STAIRCASE: "StairHandler", INTERLEAVED: "MultiStairHandler"}


@pytest.fixture
def builder(app, tmp_path, monkeypatch):
    """
    A Builder frame with a one-routine experiment whose loop dialog runs without
    blocking: only the modal wait is replaced, so the real controls and events run.
    """
    import wx
    from psychopy import experiment
    from psychopy_app.builder.dialogs import DlgLoopProperties

    frame = app.showBuilder()
    canvas = frame.flowPanel.canvas
    (tmp_path / "conds.csv").write_text("label,startVal\nlow,0.5\nhigh,0.8\n", encoding="utf-8")
    exp = experiment.Experiment()
    exp.addRoutine("trial")
    exp.flow.addRoutine(exp.routines["trial"], 0)
    exp.filename = str(tmp_path / "loops.psyexp")
    monkeypatch.setattr(frame, "exp", exp)
    monkeypatch.setattr(frame, "filename", exp.filename)
    # show the loop info in the Flow, which reads the loop type
    monkeypatch.setitem(canvas.appData, "flowSize", 2)
    monkeypatch.setitem(canvas.appData, "showLoopInfoInFlow", True)

    # exceptions raised in wx event handlers don't propagate, so collect them
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *args: errors.append(args[1]))

    def process_events():
        for _ in range(3):
            app.ProcessPendingEvents()
            wx.Yield()

    def choose(ctrls, value):
        choice = ctrls.valueCtrl.ctrl
        choice.SetSelection(choice.FindString(value))
        event = wx.CommandEvent(wx.wxEVT_CHOICE, choice.GetId())
        event.SetString(value)
        event.SetEventObject(choice)
        choice.GetEventHandler().ProcessEvent(event)
        process_events()

    def browse(ctrls, path):
        monkeypatch.setattr(wx.FileDialog, "ShowModal", lambda dlg: wx.ID_OK)
        monkeypatch.setattr(wx.FileDialog, "GetPath", lambda dlg: str(path))
        button = ctrls.valueCtrl.fileBtn
        event = wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId())
        event.SetEventObject(button)
        button.GetEventHandler().ProcessEvent(event)
        process_events()

    def dialog(actions=lambda dlg: None, ok=True):
        def show_modal(dlg):
            actions(dlg)
            if not ok:
                return wx.ID_CANCEL
            dlg.onOK(wx.CommandEvent(wx.wxEVT_BUTTON))
            return wx.ID_OK
        monkeypatch.setattr(DlgLoopProperties, "ShowModal", show_modal, raising=False)

    class Builder:
        def loop(self):
            loops = [entry.loop for entry in frame.exp.flow if entry.getType() == "LoopInitiator"]
            assert len(loops) == 1
            return loops[0]

        def insert(self, loop_type, stair_type=None):
            def actions(dlg):
                choose(dlg.globalCtrls["loopType"], loop_type)
                if stair_type:
                    choose(dlg.multiStairCtrls["stairType"], stair_type)
                    # only the file field for the chosen stair type is shown
                    for kind in ("simple", "QUEST", "questplus"):
                        ctrl = dlg.multiStairCtrls[f"conditionsFile_{kind}"].valueCtrl
                        assert ctrl.IsShown() == (kind == stair_type), kind
                    browse(dlg.multiStairCtrls[f"conditionsFile_{stair_type}"], tmp_path / "conds.csv")
            dialog(actions)
            canvas.gapMidPoints = [0, 1]
            canvas.entryPointPosList = [0, 1]
            canvas.insertLoop()
            assert not errors, errors

        def edit(self, loop_type=None, ok=True):
            def actions(dlg):
                self.dlg = dlg
                choices = dlg.globalCtrls["loopType"].valueCtrl.ctrl.GetStrings()
                assert len(choices) == len(set(choices)) == 5, choices
                if loop_type:
                    choose(dlg.globalCtrls["loopType"], loop_type)
            dialog(actions, ok=ok)
            canvas.editLoopProperties(loop=self.loop())
            assert not errors, errors

        def reload(self):
            frame.exp.saveToXML(frame.filename)
            loaded = experiment.Experiment()
            loaded.loadFromXML(frame.filename)
            frame.exp = loaded

    return Builder()


@pytest.mark.parametrize("loop_type, stair_type", [
    ("random", None),
    (STAIRCASE, None),
    (INTERLEAVED, "simple"),
    (INTERLEAVED, "QUEST"),
    (INTERLEAVED, "questplus"),
])
def test_insert_and_edit_loop(builder, loop_type, stair_type):
    builder.insert(loop_type, stair_type)
    builder.edit()
    builder.edit()
    builder.edit(ok=False)
    builder.reload()
    builder.edit()

    loop = builder.loop()
    assert loop.type == HANDLERS[loop_type]
    if stair_type:
        assert loop.params["stairType"].val == stair_type
        assert loop.params[f"conditionsFile_{stair_type}"].val == "conds.csv"
        # the conditions themselves, not the summary shown in the dialog
        assert [row["label"] for row in loop.params["conditions"].val] == ["low", "high"]


@pytest.mark.parametrize("first, second", [
    ("random", STAIRCASE),
    ("random", INTERLEAVED),
    (STAIRCASE, "random"),
    (STAIRCASE, INTERLEAVED),
    (INTERLEAVED, "random"),
    (INTERLEAVED, STAIRCASE),
])
def test_change_loop_type(builder, first, second):
    builder.insert(first)
    builder.edit(loop_type=second)
    assert builder.loop().type == HANDLERS[second]
    builder.edit()


def test_edit_interleaved_loop_from_older_version(builder):
    """Older files have one 'conditionsFile' param instead of one per stair type."""
    from psychopy.experiment import Param

    builder.insert(INTERLEAVED, "QUEST")
    loop = builder.loop()
    loop.params["conditionsFile_QUEST"].val = ""
    loop.params["conditionsFile"] = Param("conds.csv", valType="file", inputType="inv")

    builder.edit()

    # the file is the one already loaded, so its column names are no clash
    summary = builder.dlg.currentCtrls["conditions"].valueCtrl.GetLabel()
    assert summary.startswith("2 conditions"), summary
    loop = builder.loop()
    assert loop.params["conditionsFile_QUEST"].val == "conds.csv"
    assert loop.params["conditionsFile"].val == "conds.csv"
