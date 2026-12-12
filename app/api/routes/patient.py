from fastapi import APIRouter, Depends

from app.api.dependencies import require_role

router = APIRouter(prefix="/patient", dependencies=[Depends(require_role("patient"))])
