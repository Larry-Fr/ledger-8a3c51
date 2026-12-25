---
name: research-data-cleaning
version: v8-J
description: 单表/多表科研汇总表声明式清洗与质控引擎：自动语料摘要、SI量纲代数换算、近似主键与互补合并、同源Markdown质量报告及独立磁盘终验。
---

# 科研汇总表清洗与质控引擎（v8-J）

处理已发表科研汇总表、仪器或数据库转录件（支持单表与多表异构输入）。先读工单、数据字典和质控说明，服从案例 `output_contract`。**禁止从汇总表反推总体统计量，禁止插补缺失/无效值，禁止把 0 当空值，输入目录只读。**

## 一、标准 3 步闭环（`init` → 审核精修规格 → `build` → `verify`）

```bash
python -B scripts/clean_kit.py init --input /input --workdir /work --case /input/case.json --output /output
# 1) 先读 /work/corpus-digest.md（工单/字典摘要）与 /work/profile-summary.md（全表画像）
# 2) 基于预填好的 /work/clean-spec.json 对照工单审核微调规则（勿盲用 starter）
python -B scripts/clean_kit.py build --spec /work/clean-spec.json --input /input --out /output
python -B scripts/clean_kit.py verify --input /input --out /output --case /input/case.json
```

`init` 一次性输出 `corpus-digest.md`、`profile-summary.md`、预填好单表或多表骨架的 `clean-spec.json`，并在 `/output` 写入合法早期 `partial` 检查点防超时失分；`build` 完成后原子覆写全部交付物。

## 二、核心清洗与质控能力（`clean-spec.json`）

1. **单表与原生多表编排**：单表用顶层 `sources`/`key`/`fields`；多张异构表直接用顶层 `tables: [{"name":"t1","sources":[...],"key":[...],"fields":{...}}, ...]`，一次 `build` 分别输出 `cleaned/<name>_cleaned.csv` 与全局统一的 `change-log.csv`、`record-map.csv`、`quality-report.json` 及同源 `data-quality-report.md`。
2. **SI 量纲代数 + 行内单位 + 科研表达保真**：
   - 设 `"auto_units": true` 与 `"target_unit": "g/m²"`（或 `"mg/L"`、`"W"`、`"K"`），内置纯标准库 `Fraction` 可逆引擎自动精确换算复合单位（如 `mg/cm² → g/m²`、`µg/mL → mg/L`、`℃ → K`），严格区分大小写（`mW` ≠ `MW`），量纲不兼容或未知单位保留原值标 `review`。
   - 支持单元格行内单位（与 `unit_column` 冲突标 `UNIT_CONFLICT`）、排版科学计数法（`1.20×10⁻³`）、区间（`10 – 20`）与 `±` 不确定度仿射换算（偏移量绝不加到 `±` 误差宽度）。
3. **五态分离、真零守卫与截尾限边界**：未显式设 `"documented_zero_code": true` 时绝不抹零；`< LOD` / `> ULOQ` 不填数值，配 `"preserve_censored_bound": true` 自动输出换算边界列 `*_bound`。`field_type: "date"` 将无歧义日期转 `YYYY-MM-DD`，月日歧义保留原文标 `AMBIGUOUS_DATE`。
4. **近似主键归一化与去重策略族**：
   - `normalize_key` 支持 `strip`、`casefold`、`nfkc`、`collapse_spaces`、`strip_separators`（对齐 `S-001` 与 `s 001`）及 `key_aliases`；`>=16` 位 ID 与前导零作文本保留。
   - `dedupe` 支持 `by`/`priority`（权威优先）、`policy: "consistent_superset"`（互补缺失且共有列一致时无损合并，有数值冲突整组保留标 `UNRESOLVED_DUPLICATE_CONFLICT`）、`most_complete`（顺序无关内容哈希裁决）与 `hold`。
5. **全自动契约对齐与磁盘终验**：`output_contract` 支持 `file_map` 镜像自定义文件名及 `result`（自动填 `case_id`、`status`、`sources`、`uncertainty`、`contract_fields`）。局部歧义记入 `warnings[]` 不误降级整表 `status`。复杂关联可复用 `cleaning.safe_left_join`（拒绝多对多行爆炸）。

## 三、字段速查示例

```json
{"flux":{"source":"flux","rule_id":"U1","basis":"表2换算","target_unit":"g/m²","auto_units":true,"marks":{"ND":"nd"},"zero":"zero","digits":2,"preserve_censored_bound":true}}
```
