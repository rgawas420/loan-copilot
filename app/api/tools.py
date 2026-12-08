"""Tools (PARTNER_TOOLS_PROMPT.md): the Tools page's list and the calculators (Stage 1).

TOOLS_PAGE=off: every route here is 404 and the menu is hidden. Each tool also has its own switch
(TOOL_CALCULATORS) and an account-type permission (app/core/permissions.py). The calculators are code only: no
model call, no usage charge, outside the plan's question limit."""
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response

from app.api.deps import current_user, require_feature
from app.core import permissions
from app.core.config import get_settings
from app.core.ratelimit import rate_limited
from app.rag import tools_calc

router = APIRouter(prefix="/api/tools")
MAX_BODY_KEYS = 40


def _on(value: str) -> bool:
    return (value or "off").strip().lower() == "on"


def page_on() -> bool:
    return _on(get_settings().tools_page)


def calculators_on() -> bool:
    return page_on() and _on(get_settings().tool_calculators)


@router.get("")
def tools_list(user=Depends(current_user)):
    """The tools this account can open now ({"enabled": false} with TOOLS_PAGE off: the menu stays hidden)."""
    if not page_on():
        return {"enabled": False, "tools": []}
    tools = []
    if calculators_on() and permissions.allowed(user, "tools_calculators"):
        tools += [{"id": k, "group": "calculators", **v} for k, v in tools_calc.TOOLS.items()]
    return {"enabled": True, "tools": tools}


def _calculate(tool: str, data: Dict[str, Any]) -> dict:
    if not calculators_on():
        raise HTTPException(404, "The calculators are not switched on.")
    if tool not in tools_calc.CALCULATORS:
        raise HTTPException(404, "Unknown calculator.")
    if not isinstance(data, dict) or len(data) > MAX_BODY_KEYS:
        raise HTTPException(422, {"code": "tool_input", "problems": ["Check the inputs."], "message": "Check the inputs."})
    try:
        return tools_calc.run(tool, data)
    except tools_calc.ToolInputError as e:
        raise HTTPException(422, {"code": "tool_input", "problems": e.problems, "message": e.problems[0]})


@router.post("/calc/{tool}")
def calculate(tool: str, data: Dict[str, Any] = Body(...), user=Depends(require_feature("tools_calculators"))):
    return _calculate(tool, data)


@router.post("/calc/{tool}/pdf", dependencies=[Depends(rate_limited)])
def calculate_pdf(tool: str, data: Dict[str, Any] = Body(...), user=Depends(require_feature("tools_calculators"))):
    from app.services import tool_report
    pdf, name = tool_report.build(_calculate(tool, data))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
