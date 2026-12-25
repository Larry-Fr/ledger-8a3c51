# 科研汇总表清洗与质控引擎（Research Data Cleaning Skill · v8-J）

面向**已发表科研汇总表与仪器/数据库转录数据**的单/多表声明式清洗、SI 量纲代数换算、近似主键互补合并、同源 Markdown 质量报告与独立磁盘终验引擎（100% Python 3.9+ 标准库，零第三方依赖）。

## 快速开始（3 步闭环）

```bash
# 1. 智能只读画像：生成 corpus-digest.md、profile-summary.md、预填 clean-spec.json 与早期 partial 检查点
python -B scripts/clean_kit.py init --input ./input --workdir ./work --case ./input/case.json --output ./output

# 2. 对照 corpus-digest.md 审核微调 ./work/clean-spec.json

# 3. 声明式清洗与原子交付（含 cleaned/、change-log、record-map、quality-report.json 与 data-quality-report.md）
python -B scripts/clean_kit.py build --spec ./work/clean-spec.json --input ./input --out ./output

# 4. 独立磁盘终验（核验输入只读 SHA-256、行数守恒、零静默插补、Markdown/JSON 算术一致与契约对齐）
python -B scripts/clean_kit.py verify --input ./input --out ./output --case ./input/case.json

# 5. 独立重建复核
python -B ./output/reproduce_clean.py ./input ./output_recheck
```

## 与常规脚本 / 通用清洗工具的能力差异

| 维度 | 朴素脚本 / 通用表格工具 | 本 Skill（v8-J） |
| --- | --- | --- |
| 多表异构编排 | 逐表手写脚本，全局账本与报告易脱节 | 原生 `tables[]` 一次清洗，同源产出 `cleaned/`、全局账本与 `data-quality-report.md` |
| 单位与科研表达 | 手算复合幂次易错；温度偏移污染 `±` 误差 | 内置 `Fraction` 可逆 SI 量纲引擎（`mg/cm²→g/m²`、`℃→K`、`mW≠MW`）+ 行内单位冲突拦截 |
| 缺失、真零与截尾 | 常把 `0` 误归空值，或把 `<LOD` 强行填数 | 默认真零守卫 + 截尾限不插补并自动输出 `*_bound` 换算边界列 |
| 近似主键与去重 | `S-001` 与 `s 001` 失配；多对多 join 行爆炸 | `strip_separators`/`key_aliases` 对齐 + `consistent_superset` 互补无损合并 + `safe_left_join` |
| 交付与防超时 | 超时交白卷；失败残留半成品 | `init` 写早期 `partial` 检查点 + 临时目录原子提交 + `verify` 独立磁盘终验 |

## 验证与示例

- 正负向自测（16 项）：`python -B -m unittest discover -s tests -p "test_*.py" -v`
- 可执行 5 案例基准 + 10 项故障矩阵：`python -B benchmarks/run_benchmark.py`
- 离线演示案例：`examples/water_quality_case/`
