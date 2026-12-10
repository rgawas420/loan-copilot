"""Admin > Tools (PARTNER_TOOLS_PROMPT.md Stage 6): each tool's switch, the FOIR calculator's default limit and which
account types see each tool, over the .env values (app/services/tool_settings.py)."""
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts, tool_settings

router = APIRouter(prefix="/api/admin/tools")


class SettingsIn(BaseModel):
    tools_page: Optional[str] = Field(None, max_length=10)
    tool_calculators: Optional[str] = Field(None, max_length=10)
    tool_knowledge: Optional[str] = Field(None, max_length=10)
    tool_company_category: Optional[str] = Field(None, max_length=10)
    tool_pincode: Optional[str] = Field(None, max_length=10)
    tool_cibil: Optional[str] = Field(None, max_length=10)
    tool_foir_default: Optional[float] = None
    access: Optional[Dict[str, Optional[List[str]]]] = None   # tools_* -> account types; null = the built-in rule


@router.get("/settings")
def get_settings_(_=Depends(admin_user)):
    return tool_settings.view()


@router.put("/settings")
def save_settings(body: SettingsIn, admin=Depends(admin_user)):
    values = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    try:
        out = tool_settings.update(values)
    except tool_settings.ToolSettingsError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "admin_tools_settings", ", ".join(sorted(values)) or "no change")
    return out


@router.delete("/settings")
def reset_settings(admin=Depends(admin_user)):
    out = tool_settings.reset()
    accounts.log(admin["id"], "admin_tools_settings_reset")
    return out
