# 游戏核心功能测试与自动化测试平台

面向游戏测试开发岗的自建被测系统 + 自动化测试工程：自己写一个带故障注入的 Mock 游戏服务，
再用 pytest 把 120+ 条用例自动跑完，输出报告与缺陷记录。

## 为什么做这个

真实的游戏后端拿不到、也改不动。所以这里自己实现一个**规则足够真实**的游戏服务：
账号登录、角色经验升级、任务状态机、背包容量、奖励幂等——这些正是线上最容易出缺陷的地方。

服务端内置 **8 个故障开关**，打开后立刻复现一类典型缺陷（重复领奖、并发超发、负数奖励、
背包超限、越权访问、弱密码、经验溢出、Token 失效）。这让每一条用例都能被证明“真的能抓到问题”，
而不是写完就一直绿。

## 目录

```
server/          Mock 游戏服务（FastAPI + SQLite）
  app/           路由、鉴权、故障开关、种子数据
tests/           pytest 接口自动化与 Playwright 冒烟
docs/            测试计划、用例表、缺陷记录、报告、总结
```

## 快速开始

```bash
pip install -r requirements.txt

# 1. 启动被测服务
cd server
python -m uvicorn app.main:app --port 8000
# 接口文档 http://127.0.0.1:8000/docs

# 2. 恢复初始数据（清空数据、关闭全部故障开关）
curl -X POST http://127.0.0.1:8000/api/v1/_reset

# 3. 跑自动化
cd ..
python -m pytest tests/api -v --html=docs/测试报告.html --self-contained-html
```

默认账号：`tester / Passw0rd1`、`tester2 / Passw0rd2`。

## 故障开关（演示用）

```bash
curl -X POST http://127.0.0.1:8000/api/v1/_faults/duplicate_claim \
     -H "Content-Type: application/json" -d '{"enabled": true}'
```

| 开关 | 模拟的缺陷 | 对应用例 |
|---|---|---|
| duplicate_claim | 领奖跳过幂等校验，可重复领 | TC-QST-015 / TC-FLT-001 |
| race_claim | 读状态与写库之间有并发窗口 | TC-QST-018 / TC-FLT-002 |
| negative_reward | 奖励数量为负，领奖反而扣道具 | TC-FLT-003 |
| overflow | 忽略背包容量上限 | TC-INV-008 / TC-FLT-004 |
| no_auth | 跳过鉴权，可越权读写 | TC-AUT-003 |
| weak_password | 注册不做密码强度校验 | TC-AUTH-009 / TC-FLT-005 |
| unbounded_exp | 经验无上限，等级可破 60 | TC-PLY-011 / TC-FLT-006 |
| token_expired | 有效 Token 被判过期 | TC-AUT-002 |

## 文档

- [测试计划](docs/测试计划.md)
- [测试用例表](docs/测试用例.xlsx)（121 条）
- [缺陷记录](docs/缺陷记录.md)
- 测试报告与总结：跑完自动化后生成
