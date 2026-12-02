"""测试支撑接口：故障开关与数据重置。

这两个接口不属于游戏业务，只给自动化用例和演示用；
真实项目里会挂在 /__test 或受 IP 白名单保护。
"""

from fastapi import APIRouter
from pydantic import BaseModel

from .. import faults
from ..db import db
from ..deps import ApiError
from ..security import iso, now

router = APIRouter(prefix="/_faults", tags=["测试支撑"])


class FaultIn(BaseModel):
    enabled: bool


@router.get("")
def list_faults():
    return {"faults": faults.snapshot(), "catalog": faults.FAULT_CATALOG}


@router.post("/{name}")
def toggle(name: str, body: FaultIn):
    try:
        faults.set_fault(name, body.enabled)
    except KeyError:
        raise ApiError(404, "FAULT_NOT_FOUND", "未知的故障开关")
    return {"name": name, "enabled": body.enabled}
