from fastapi import APIRouter, Body, Depends
from typing import Dict, Any

from app.security.dependencies import require_admin_user

router = APIRouter(tags=["internal-debug"], dependencies=[Depends(require_admin_user)])

@router.post("/debug/echojson")
def echojson(payload: Dict[str, Any] = Body(...)):
    # middleware will block if too big; this just echoes size
    return {"ok": True, "size": len(str(payload))}
