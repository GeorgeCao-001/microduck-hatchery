# Microduck Hatchery 开发约定

## 架构与硬件

- 遵循 `docs/ARCHITECTURE.md` 和 `docs/microduck-hatchery-architecture-v2.md`，复用现有 crate 并保留边界。迁移前对照 `src/Cargo.toml` 和 `docs/UPSTREAM_IMPORT.json` 核实模块及路径。
- `docs/official-microduck/` 仅供参考。`web/` 负责前端，设备控制由 `src/` 中的 robotd 和 duck-control 负责。
- 按 Radxa Zero 3W / FT 实际配置适配，硬件差异放在 bus / io 层。保留含嘴部在内的 15 个关节，区分三种索引。

## 协作与验证

- 按用户最新决定执行，保留已有修改。引入源码、新增依赖、部署、控制实机、提交或推送须有用户授权，已有授权可沿用。
- 教程与联调先审查后实现。针对受影响的行为验证，冒烟测试日志放在工作区外。区分样例、原作者结果和团队实测。
- 按需同步文档与 `logs/PROJECT_LOG.md`。用户禁止记录的事项不得写入任何记录。
