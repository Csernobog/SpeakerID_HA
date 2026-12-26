"""Static Ingress UI shell and isolated, reusable legacy workflow panels."""
from pathlib import Path
import re
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

ROOT = Path(__file__).parent
router = APIRouter()
PANELS = {"samples": "training.html", "devices": "satellites.html",
          "train": "model_training.html", "compare": "model_comparison.html",
          "setup": "model_activation.html", "acquire": "model_training.html",
          "storage": "storage.html"}

@router.get("/ui/panels.js")
def panel_scripts():
    # Trusted, packaged scripts only. Each is scoped to its own shadow root;
    # neither inline eval nor a nested frame is required.
    parts = ["window.SpeakerPanels = Object.create(null);"]
    refreshers = {"samples": "load", "devices": "load", "train": "async () => {await refreshPlans(); await refresh();}",
                  "compare": "refreshLists", "setup": "refreshList", "acquire": "refresh", "storage": "load"}
    for name, file in PANELS.items():
        script, = re.findall(r"<script>(.*?)</script>", (ROOT / file).read_text(encoding="utf-8"), re.S)
        parts.append(f"""window.SpeakerPanels.{name} = function(root, appBaseUrl, translate, language, translateError) {{
const document = {{
 getElementById: id => root.getElementById(id),
 querySelector: q => root.querySelector(q),
 createElement: (...a) => window.document.createElement(...a),
 createTextNode: (...a) => window.document.createTextNode(...a)
}};
const location = {{pathname: appBaseUrl.pathname, origin: appBaseUrl.origin}};
const fetch = (path, opts) => window.fetch(new URL(path, appBaseUrl), opts).catch(() => {{throw Error(translateError(null));}});
const setInterval = (fn, delay) => {{
 const id=window.setInterval(() => {{
 if (!root.host.isConnected) window.clearInterval(id);
 else if (root.host.getClientRects().length) fn();
 }}, delay); return id;
}};
{script}
return {refreshers[name]};
}};""")
    return Response("\n".join(parts), media_type="application/javascript")

@router.get("/ui/{asset}")
def asset(asset: str):
    allowed = {"shell.css": "text/css", "shell.js": "application/javascript",
               "en.json": "application/json", "hu.json": "application/json"}
    if asset not in allowed:
        raise HTTPException(404)
    return FileResponse(ROOT / "ui" / asset, media_type=allowed[asset])


from pydantic import BaseModel
from typing import Literal
import ui_localization


class LanguageRequest(BaseModel):
    language: Literal["en", "hu"]


@router.get("/api/ui-language")
def language_status():
    return {"language": ui_localization.selected()}


@router.put("/api/ui-language")
def language_update(body: LanguageRequest):
    try:
        return {"language": ui_localization.set_language(body.language)}
    except (OSError, RuntimeError) as exc:
        raise HTTPException(503, "Storage unavailable") from exc
