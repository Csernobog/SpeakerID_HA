"""Portable locale completeness, UI routing and notification regression."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch
import daily_summary
import ui_localization
import revamp_ui
import web_app
import addon_app
from test_family_preferences import request


class MainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_main = self.skip = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main = True
        if tag in ("script", "style"):
            self.skip = True
        if self.in_main:
            self.text += [v for k, v in attrs if k in ("title", "aria-label", "placeholder") and v]

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if self.in_main and not self.skip and data.strip():
            self.text.append(data.strip())


def test():
    root = Path(revamp_ui.__file__).parent
    en, hu = (json.loads((root / "ui" / (lang+".json")).read_text()) for lang in ("en", "hu"))
    assert en.keys() == hu.keys()
    for key in ("panel", "states", "info", "errors", "notifications"):
        assert en[key].keys() == hu[key].keys(), key
    for name in set(revamp_ui.PANELS.values()):
        source = (root/name).read_text()
        parser = MainText()
        parser.feed(source)
        assert not set(parser.text) - set(en["panel"]) - {"–", "·", "X-Device-ID"}, name
        script = source.split("<script>")[1].split("</script>")[0]
        for m in re.finditer(r"""tr\((['"])(.*?)\1\)""", script):
            assert m[2].replace(r"\n", "\n") in en["panel"], (name, m[2])
    shell = (root/"ui"/"shell.html").read_text()
    assert 'id="labeling-panel"' in shell and 'id="score"' in shell
    assert 'id="samples-details"' not in shell
    assert 'brand-icon' in shell
    assert request(web_app.app, "GET", "/api/ui-language", host="192.0.2.1").status_code == 403
    assert request(addon_app.app, "GET", "/api/ui-language").status_code == 404
    with TemporaryDirectory() as folder, patch.object(ui_localization, "FILE", Path(folder)/"ui_language.json"):
        assert request(web_app.app,"GET","/api/ui-language").json()=={"language":None}
        assert request(web_app.app,"PUT","/api/ui-language",{"language":"xx"}).status_code==422
        assert request(web_app.app,"PUT","/api/ui-language",{"language":"en"}).status_code==200
        assert ui_localization.selected()=="en"
        assert "suspended" in ui_localization.notification_words()["PROTECTED"]
        assert request(web_app.app,"PUT","/api/ui-language",{"language":"hu"}).status_code==200
        assert "felfüggesztve" in ui_localization.notification_words()["PROTECTED"].lower()
        assert request(web_app.app,"GET","/api/ui-language").json()=={"language":"hu"}
    snapshot={"samples":{"total":3,"labeled":2,"unlabeled":1,"new_since_training":0},"recognition":{}}
    assert "Total audio samples: 3" in daily_summary.message(snapshot,"en")
    assert "Összes hangminta: 3" in daily_summary.message(snapshot,"hu")
    print("UI LOCALIZATION, LABELING, SCORE AND LANGUAGE SETTING PASS")


if __name__=="__main__":
    test()
