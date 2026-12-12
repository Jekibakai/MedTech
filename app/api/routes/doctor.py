from fastapi import APIRouter, Depends

from app.api.dependencies import require_role

router = APIRouter(prefix="/doctor", dependencies=[Depends(require_role("doctor"))])
