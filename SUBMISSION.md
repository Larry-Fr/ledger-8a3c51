# 科研汇总表清洗 v8-J · 参赛说明

## 好任务
按论文转录工单恢复单表或多表汇总数据中可证实的测量值与样本身份。保留原文、真零、未检出、截尾限边界、缺失原因与异常值，避免静默插补、单位数量级失误或从汇总统计反推个体。

## 好作品
使用 Python 3.9+ 纯标准库（零第三方依赖），围绕 Harbor 真机复杂案例构建五大核心模块：
1. **原生多表编排与同源 Markdown 质量报告**：支持顶层 `tables[]` 一次清洗多张异构表，统一产出 `cleaned/<name>_cleaned.csv`、`change-log.csv`、`record-map.csv`、`quality-report.json` 与算术 100% 锁死的 `data-quality-report.md`。
2. **纯标准库 SI 量纲代数引擎（`units_engine.py`）**：用 `fractions.Fraction` 可逆闭环自动换算复合幂次与仿射温度（`mg/cm² → g/m²`、`1.20×10⁻³ mW → W`、`25.0 ± 0.5 ℃ → K` 且偏移不污染误差宽度），严格区分 `mW` ≠ `MW`，支持行内单位拆分与 `UNIT_CONFLICT` 守卫。
3. **近似主键归一化与 `consistent_superset` 互补合并**：支持 `strip_separators`/`key_aliases` 对齐 `S-001` 与 `s 001`，互补无冲突行无损合并、冲突行全部保留标 `UNRESOLVED_DUPLICATE_CONFLICT`；配套 `safe_left_join` 拒绝多对多行爆炸。
4. **智能 `init` 与独立磁盘终验**：`init` 自动输出工单摘要 `corpus-digest.md`、`profile-summary.md`、预填 `clean-spec.json` 及早期 `partial` 检查点；`verify` 独立重读磁盘核验输入只读哈希、行数守恒、Markdown/JSON 算术一致与契约对齐。

## 好效果
- 本地可执行基准 `benchmarks/run_benchmark.py`（5 组离线对照案例 + 10 项故障注入矩阵，非官方隐藏案例）：v8-J `5 / 5` 全通过（`15 / 15` 目标单元格 `0` 错误、`verify` 全通过、`reproduce_clean.py` SHA-256 100% 一致）；真实运行的朴素脚本共出现 `14` 处错误单元格与 `2` 次解析崩溃；10 项故障矩阵拦截 `10/10`（无核对基线 `0/10`），合法重排与真零误报 `0`。
- 全套正负向自测（`16 / 16`）通过；`check_submission.py` 0 项红线错误。
- 历史平台实测演进：`159992`（71.33）→ `171116`（73.33）→ `171266`（74.33）→ `181472`（75.00）→ `181625`（75.33）；v8-J 待授权后提交评测。
