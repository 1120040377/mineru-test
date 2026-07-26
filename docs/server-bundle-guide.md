# 500 MB 内服务器传输包使用说明

## 包内有什么

`mineru-bench-slim.zip` 使用固定、可追溯的两组原始输入：

- OmniDocBench `quality-hard`：296 张未经重编码的官方页面图片，包含对应的
  296 条标注和样本索引。
- ParseBench `matched-native`：300 份未经修改的原生文字层 PDF，包含对应的
  样本索引。

包内不放可再生成的 300 份扫描 PDF、50/200 页长 PDF、MinerU 模型权重和完整
1,651 页 OmniDocBench。这样既不通过降质图片伪造“压缩”，也不会把重复数据上传
两遍。

## 上传与校验

把 ZIP 和它旁边的 `.sha256` 文件上传到服务器数据盘。示例：

```bash
scp packages/mineru-bench-slim.zip \
  packages/mineru-bench-slim.zip.sha256 \
  root@<server>:/data/mineru-bench/
ssh root@<server>
cd /data/mineru-bench
sha256sum -c mineru-bench-slim.zip.sha256
unzip mineru-bench-slim.zip
cd mineru-bench-slim
sha256sum -c BUNDLE_SHA256SUMS
```

必须在解压后的 `mineru-bench-slim` 根目录执行后续命令。包内清单有两类路径：
相对 `manifests/` 的路径和相对项目根目录的路径；运行器兼容两者。

## 在服务器生成派生 PDF

下面的依赖只用于生成测试输入。若 MinerU 环境已有这些包，可直接复用；否则在
数据盘单独建虚拟环境：

```bash
python3 -m venv .venv-tools
source .venv-tools/bin/activate
pip install Pillow pypdf pymupdf
```

生成 300 份与原生 PDF 同页的 200 DPI 无文字层版本，以及 50/200 页配对长文档：

```bash
python scripts/build_matched_pdf_pairs.py \
  --native-manifest manifests/public-native-text-balanced.csv \
  --native-index datasets/index/parsebench-2805a1d940f9/pdf_index.csv \
  --output-dir datasets/derived/parsebench-2805a1d940f9 \
  --manifest-dir manifests \
  --dpi 200 \
  --bundle-pages 50 200
```

脚本会生成并校验：

```text
manifests/public-matched-native.csv
manifests/public-matched-raster.csv
manifests/public-matched-native-long.csv
manifests/public-matched-raster-long.csv
datasets/derived/parsebench-2805a1d940f9/matched_pair_map.csv
datasets/derived/parsebench-2805a1d940f9/matched_long_page_map.csv
datasets/derived/parsebench-2805a1d940f9/SHA256SUMS
```

若要把 296 张 `quality-hard` 图片预先包装成单页扫描 PDF，再执行：

```bash
python scripts/build_pdf_corpus.py \
  --dataset-dir datasets/source/OmniDocBench-aa1ee96d106d \
  --sample-index datasets/index/aa1ee96d106d/sample_index.csv \
  --output-dir datasets/derived/aa1ee96d106d \
  --manifest-dir manifests \
  --skip-long
```

这些生成步骤在正式计时前完成，不计入 MinerU 耗时。派生文件可删除后按相同输入
和参数重建；源文件不能在不同硬件测试之间改变。

## 冒烟验证

先验证运行器能读取两种清单格式：

```bash
python scripts/run_benchmark.py --help
python -m py_compile scripts/*.py tests/mock_mineru.py
```

随后从 `public-matched-native.csv` 与 `public-matched-raster.csv` 各取 3 个相同
`sample_id` 执行 MinerU，确认：

- 两边页面数相同；
- raster PDF 的可提取文字数为 0；
- 每个任务结果保留 `sample_id`、`source_sha256` 和 `dataset_commit`。

## 结论边界

该包足够完成硬件吞吐对比、并发/窗口调参、原生与 OCR 同页对比、长文档内存
压力，以及固定 296 页高难集的质量回归。

它不能产生“完整 1,651 页 OmniDocBench 最终质量分”。如果候选参数定稿后需要
正式 `quality-full` 结论，应在服务器直接下载锁定 commit 的其余原始页面，或
上传完整数据；不能把缩小或有损重编码后的图片冒充官方全量集。
