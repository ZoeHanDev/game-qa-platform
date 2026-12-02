"""故障开关：本项目最关键的演示设计。

每个开关模拟一类真实线上缺陷，默认全关。通过
    POST /api/v1/_faults/{name}  {"enabled": true}
打开后，自动化用例应当由“通过”转为“失败”，演示
“发现缺陷 → 记录复现路径 → 修复（关开关）→ 回归转绿”的闭环。

开关只影响行为，不改变接口契约，所以同一套用例可以直接跑两遍。
"""

import threading

# name -> (说明, 预期被哪类用例捕获)
FAULT_CATALOG = {
    "no_auth": ("跳过 Token 校验，任何人可读写任意用户数据", "越权 / 鉴权用例"),
    "token_expired": ("把有效 Token 也判为过期", "登录态失效用例"),
    "duplicate_claim": ("跳过“已领取”校验，可重复领奖", "幂等 / 重复领取用例"),
    "race_claim": ("领奖时去掉事务锁并插入延时，制造并发窗口", "并发重复发奖用例"),
    "negative_reward": ("奖励数量允许为负数，领取后扣减玩家资产", "边界 / 数值异常用例"),
    "overflow": ("忽略背包容量上限", "背包超限用例"),
    "weak_password": ("注册时不做密码强度校验", "输入校验用例"),
    "unbounded_exp": ("经验值无上限，可无限溢出升级", "数值越界用例"),
}

_lock = threading.Lock()
_state = {name: False for name in FAULT_CATALOG}


def enabled(name: str) -> bool:
    with _lock:
        return bool(_state.get(name, False))


def set_fault(name: str, value: bool) -> None:
    if name not in FAULT_CATALOG:
        raise KeyError(name)
    with _lock:
        _state[name] = bool(value)


def snapshot() -> dict:
    with _lock:
        return dict(_state)


def reset() -> None:
    with _lock:
        for k in _state:
            _state[k] = False
