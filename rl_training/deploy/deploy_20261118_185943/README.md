# XgoDuck 部署策略导出

| 策略 | checkpoint | 部署包 |
|---|---|---|
| 行走＋倒地恢复混合 | model_5500.pt | [xgoduck_velstand_5500.zip](xgoduck_velstand_5500.zip) |
| 坐下＋起身 | model_10000.pt | [xgoduck_sitstand_10000.zip](xgoduck_sitstand_10000.zip) |

两者均为50 Hz、61维输入、14维输出，并已内嵌观测归一化。两者命令语义不同，详见各包 README 和 deployment_contract.json。
