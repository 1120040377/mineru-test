# MinerU Bench Viewer

线上：<https://1120040377.github.io/mineru-test/>

Vue 3 + Vite 的本地测评结果工作台。数据来自仓库根目录的 `results/`、
`reports/`、`manifests/` 和 `docs/`，不在前端手工维护指标。

```powershell
cd web
npm install
npm run dev
```

`predev` 与 `prebuild` 会调用 `scripts/build_site.py`，生成 `public/data.js`。

## 样本库默认不发布

并发对比页可以列出 `server-perf-30` 的原始页面并提供下载，但这些页面来自
OmniDocBench，其许可声明仅供研究、不得再分发。因此该功能默认关闭，只有显式
opt-in 才会把页面复制进 `public/samples/`：

```powershell
$env:MINERU_SITE_PUBLISH_SAMPLES = "1"
python -m pip install Pillow
npm run data
```

**开启后构建出的 `dist/` 不可用于公开部署。** GitHub Pages 的流水线
（`.github/workflows/pages.yml`）不设置该变量，并在上传前检查产物里没有
`samples/` 目录、`data.js` 里 `samples_published` 不为 true，任一不满足即失败。
没有样本时页面会自动隐藏该入口，`npm run verify` 也会跳过对应检查。

生产构建与验证：

```powershell
npm run build
npm run preview -- --host 127.0.0.1
npm run verify
```

`npm run verify` 默认检查 `http://127.0.0.1:4173`，覆盖桌面/移动视口、
筛选、详情 Tab、对比切换、报告切换、样本下载和移动导航。换端口用
`VERIFY_URL=http://127.0.0.1:4174 npm run verify`。

## 调用方式（transport）

同一台机器上，每个文档启动一个 `mineru` 进程（`cli`）与常驻 HTTP 会话直连
API（`api`）的吞吐相差约 3 倍——差值是每文档约 10.5 秒的进程启动与退出，
与文档页数无关。生产部署走 `api`。

因此站点在数据层就把两者分开，任何会误导的混排都要能被看出来：

- `build_site.py` 给每个用例写入 `transport`（2026-07-25 之前的用例没有该
  字段，一律按 `cli` 处理）；
- 并发曲线按调用方式各建一条（`concurrency-sweep-api` / `-cli`），总览页
  可切换，默认显示生产路径；
- 用例列表带调用方式标签，可按调用方式筛选；跨调用方式按吞吐、延迟或成本
  排序时会给出警告，因为那是在比较两件不同的事；
- 总览页的推荐配置由 `collect_recommendation()` 从 api 组实测数据推导，与
  `reports/final-report.md` 第 10 节同源，不在前端手写数字。

## 容量规划页

`/#/capacity` 把「这台机器能吃多少量」做成可算的：各类文档的单份耗时来自实测
用例，输入构成由使用者按页数占比填写，页面实时算出加权每页耗时、每小时页数和
扣除余量后的规划值。

数据由 `build_site.py` 的 `collect_capacity_model()` 生成，三层来源在页面上分别
标注，不混为一谈：

- **实测**：单页原生 / 扫描 / 困难图片，直接来自 api 调用方式的用例；
- **折算**：长文档只有 cli 用例，按实测的每文档进程开销折算到 api 口径；
- **推算**：长文档的并发放大没有实测，用 GPU 利用率倒推的上限取值，是乐观值。

页面同时给出后台队列的排空速率——长文档到达速率超过它，队列会无限增长，这是
比延迟更硬的约束。`npm run verify` 会检查切换预设后数字确实重算，防止页面显示
一个看起来合理但其实是冻结的值。

## 已被推翻的结论

`conclusion-index.csv` 里以「已作废」开头的条目会被标记 `retracted`，它们
保留在索引中以备审计，但不出现在任何读起来像当前建议的位置；总览页把它们
单独放在「已被推翻的判断」区块里。
