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
