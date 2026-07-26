# 测试结论与文件索引追溯规范

每条测试结论必须能沿以下链路反查：

```text
conclusion_id
  -> case_id / comparison_case_id
  -> results/<case_id>/summary.json
  -> results/<case_id>/benchmark_results.csv
  -> task_id / sample_id / source_sha256
  -> manifests/public-*.csv
  -> datasets/index/<commit>/sample_index.csv
  -> datasets/source/OmniDocBench-<commit>/<source_relpath>
```

原生/扫描配对结论使用第二条链路：

```text
conclusion_id
  -> native case_id / raster case_id
  -> results/<case_id>/summary.json
  -> manifests/public-matched-{native,raster}*.csv
  -> datasets/derived/parsebench-2805a1d940f9/matched_pair_map.csv
  -> sample_id / native_sha256 / raster_sha256
  -> datasets/index/parsebench-2805a1d940f9/pdf_index.csv
  -> datasets/source/ParseBench-2805a1d940f9/docs/text/<source PDF>
```

## 稳定标识

| 字段 | 含义 | 是否允许变化 |
|---|---|---|
| `dataset_commit` | 官方数据仓库完整 commit | 同轮评测不可变 |
| `sample_id` | 根据官方图片文件名生成的稳定 ID | 不可变 |
| `source_sha256` | 实际输入文件内容哈希 | 不可变 |
| `manifest_sha256` | 本轮输入集合及顺序 | 同 case 不可变 |
| `task_id` | 一次执行任务，包含重复序号 | 每次运行唯一 |
| `case_id` | 一组硬件和参数配置 | 每组唯一 |
| `conclusion_id` | 最终报告中的一条结论 | 每条唯一 |

OmniDocBench 使用 `odb-<16位哈希>`；ParseBench 使用 `pb-<PDF SHA256前16位>`
作为 `sample_id`。配对的原生版和扫描版共享同一个 `sample_id`，但各自保存
独立的 `source_sha256`。

## 结论证据表

最终结论写入 `reports/conclusion-index.csv`。最低要求：

- 性能结论引用 `case_id`、对比 case、指标、数值和 `summary.json`。
- 类别结论引用 manifest、过滤条件和相关 `sample_id`。
- 失败结论列出全部失败 `task_id` 与错误日志。
- 质量结论引用 OmniDocBench 结果文件和 prediction-to-sample 索引。
- 原生/扫描差异结论必须引用相同 `sample_id` 集合、配对映射以及两边的
  `manifest_sha256`，不得用两批不同内容的 PDF 推导路径性能差异。
- 不允许仅在报告中写“更快”“更准”，却没有证据文件和过滤条件。

## 派生 PDF

派生 PDF 必须增加一份页面映射：

```csv
derived_pdf_id,derived_pdf_sha256,page_number,sample_id,source_sha256
```

这样长 PDF 的任一结果都可以反查到组成它的官方页面。合成长 PDF 只用于性能、
内存和稳定性结论，不能用于跨页语义质量结论。
