# 测试结论目录

`conclusion-index.csv` 由 `scripts/build_conclusion_index.py` 生成，不手工填写
数值。每条结论的 `metric_value` 在构建时从对应的 `summary.json` 或对比结果里
解析；证据文件缺失或指针失效会让构建失败，而不是留下一个过期的数字。

重新生成：

```bash
python scripts/build_conclusion_index.py
```

## 当前覆盖范围

已写入结论的是 RTX 3090 单卡、`hybrid-engine` + `effort=medium` 后端下的
性能与路径差异：单并发基线、并发扫描（1～8）、容量拐点判据、原生与扫描 PDF
同页配对、50 页长文档吞吐，以及 `pdftext`/`pypdfium2` 版本不兼容事故。

尚未写入结论、仍在进行或未开始的部分：

- 处理窗口、渲染线程和 CPU 线程参数的最优值；
- `pipeline`、`vlm-engine`、`hybrid-engine high` 三个后端的质量锚点；
- OmniDocBench 质量指标（评测器已拉取到 `tools/OmniDocBench`，尚未接入）；
- 200/500 页长文档压力集与 2～4 小时长稳测试。

在这些测试完成前，不在本目录预填推测性结论。

## 反查链路

1. 每个 case 在 `results/<case_id>/` 生成任务 CSV、GPU 与系统监控 CSV、
   环境快照、`summary.json` 和 `report.md`。
2. 每份 `summary.json` 的 `provenance` 记录 manifest SHA256、dataset commit、
   `sample_id` 数量和源文件哈希数量。
3. 结论写入 `conclusion-index.csv`，引用 case、对比 case、证据文件和过滤条件。
4. 完整反查规则见 `docs/result-traceability.md`。
