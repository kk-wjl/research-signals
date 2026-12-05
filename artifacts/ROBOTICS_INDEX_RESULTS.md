# OpenAlex 本地向量库实验

在 Apple Silicon Mac 上对比了 NumPy CPU 精确 KNN 和 Faiss 1.13.2 HNSW。两种后端共享 OpenAlex 去重后的 1,578 篇论文、384 维 MiniLM 向量、BM25 候选、RRF、任务重排和作者聚合。发布日期范围为 2026-05-28 至 2026-11-28，含首尾。语料来自六条主题查询，每条最多取 700 条，包含预印本和综述。

## 向量检索延迟与 Recall@25

12 条查询，每条每种配置预热后重复 80 次，共 960 次单查询计时。延迟只包含内存中的向量 Top‑25，包括 Python 调用和结果返回。查询编码、BM25、重排、网络和网页生成卡片的时间另计。Recall@25 是 HNSW 与精确 Top‑25 的交集大小除以 25，表里取 12 条查询的平均。

| 向量后端 | p50（µs） | p95（µs） | 平均 Recall@25 |
| --- | ---: | ---: | ---: |
| NumPy CPU 精确 KNN | 24.1 | 26.9 | 100.00% |
| Faiss HNSW · efSearch=32 | 21.2 | 23.0 | 99.33% |
| Faiss HNSW · efSearch=64 | 29.0 | 31.2 | 99.67% |
| Faiss HNSW · efSearch=128 | 49.8 | 53.7 | 100.00% |

HNSW 的 M 为 32，efConstruction 为 100。网页示例使用 efSearch=64。这个配置平均找回 299/300 个精确近邻，唯一一个漏项出现在失败重抓查询，前五张作者卡保持同样次序。

## 作者 Precision@5

三条开发查询用同一组直接证据判定标准。Precision@5 是该查询前五张作者卡里、主证据满足条件的比例。这次评估由助手逐篇核对摘要和可用原文；合著证据只支持论文研究主题，个人贡献与身份另需确认。

| 查询 | HNSW Recall@25 | 精确 Precision@5 | HNSW Precision@5 | 两组前五及顺序 |
| --- | ---: | ---: | ---: | --- |
| 抓取中尽早检测滑移 | 100% | 4/5 | 4/5 | 相同 |
| 真机抓取不稳或失败后重抓 | 96% | 1/5 | 1/5 | 相同 |
| 多指手触觉滑移检测或重抓 | 100% | 3/5 | 3/5 | 相同 |
| 平均 | | 53.3% (8/15) | 53.3% (8/15) | 相同 |

## 抓取中尽早检测滑移

> I want to talk to a researcher who detects early slipping from tactile signals during a robotic grasp, before the object falls.

Original robotics research using tactile signals to detect slip during grasp or contact. Slip prediction or detection counts; a general grip classifier or a passive sensor material does not.

| 排名 | 研究者 | 主证据论文 | 直接匹配 | 判定依据 |
| ---: | --- | --- | :---: | --- |
| 1 | [Maurizio Valle](https://openalex.org/A5010811199) | [Contact Events and Slip Onset Detection Based on a Piezoelectric Sensing System and Embedded Machine Learning](https://www.researchgate.net/publication/410268275_Contact_Events_and_Slip_Onset_Detection_Based_on_a_Piezoelectric_Sensing_System_and_Embedded_Machine_Learning) · 2026-07-16 | 是 | 用装在三轴机器人的压电指尖识别接触和滑移起始，属于受控接触实验。 |
| 2 | [Juwesh Binong](https://openalex.org/A5005357864) | [Design and Testing of Different Sensor Electrode Grids for Tactile Sensing](https://doi.org/10.1109/lsens.2026.3707945) · 2026-07-08 | 否 | 电极网格的载荷与电阻测试，现有证据未展示抓取中检测滑移。 |
| 3 | [Ali Sadighi](https://openalex.org/A5089450605) | [Vision-based tactile sensing for robotic grasping: An autoencoder-based approach to generalizable slip detection](https://doi.org/10.1016/j.rineng.2026.111965) · 2026-07-13 | 是 | 用光学触觉图像检测滑移，并接到抓取闭环控制。 |
| 4 | [jiangyu Hu](https://openalex.org/A5135315253) | [Slip detection with combined tactile and visual information](https://www.sciencedirect.com/science/article/pii/S0924424726011477) · 2026-10-14 | 是 | 用 GelSight 加外部图像，在机器人抓取与提起数据中识别滑移。 |
| 5 | [Aghil Yousefi‐Koma](https://openalex.org/A5019618228) | [A flexible piezoresistive tactile measurement system with hierarchical event-driven signal processing for real-time incipient slip detection and localization](https://www.sciencedirect.com/science/article/pii/S0263224126034913) · 2026-11-04 | 是 | 用指尖阵列定位早期滑移，并验证闭环抓取稳定。 |

## 真机抓取不稳或失败后重抓

> Who used tactile feedback to regrasp an object after a failed pickup or unstable grip on a physical robot?

Original research showing a physical robot using tactile feedback to adjust or retry a grasp after instability or failure. Generic grasp planning, detection alone, or a policy with no documented grasp recovery does not count.

| 排名 | 研究者 | 主证据论文 | 直接匹配 | 判定依据 |
| ---: | --- | --- | :---: | --- |
| 1 | [Young Min Kim](https://openalex.org/A5100438028) | [Real-Time Force Regulation for Whole-Hand Dexterous Grasping](https://doi.org/10.48550/arxiv.2609.30082) · 2026-09-24 | 否 | 确实有真机重抓，控制使用物体跟踪和本体感知，缺少所要求的触觉反馈。 |
| 2 | [Jean-Philippe Roberge](https://openalex.org/A5019399641) | [Shape-Based Extrapolation of Contact Patterns to Support Tactile Regrasping](https://doi.org/10.20965/jrm.2026.p0740) · 2026-06-20 | 否 | 用触觉外推接触区域，现有证据未展示失败或不稳后在真机上重抓。 |
| 3 | [Roberto Calandra](https://openalex.org/A5002235575) | [Temporal Visuo-Tactile Learning for Dexterous Grasp Stability](https://doi.org/10.48550/arxiv.2610.10283) · 2026-10-07 | 是 | 用真机触觉和视觉预测抓取稳定性，在抬起前对不稳抓取重抓。 |
| 4 | [Taşkın Padır](https://openalex.org/A5009032681) | [Exploring Proximity and Tactile Sensing for Robotic Manipulation](https://doi.org/10.48550/arxiv.2611.03489) · 2026-11-02 | 否 | 包括预抓调整，现有证据未展示不稳或失败后触发重抓。 |
| 5 | [Pei Zhao](https://openalex.org/A5100556468) | [Ego2Real: Learning Bimanual Dexterous Manipulation from Egocentric Visuo-Tactile Demonstrations](https://doi.org/10.48550/arxiv.2611.32101) · 2026-11-24 | 否 | 把触觉用于人类演示和训练奖励，现有证据未展示真机用触觉恢复失败抓取。 |

## 多指手触觉滑移检测或重抓

> Find researchers who worked on tactile slip detection or regrasping on a multi-finger robot hand in the last six months.

Original research explicitly using tactile feedback for slip detection or reactive regrasp on a dexterous or multi-finger robotic hand. A two-jaw gripper or unspecified hand is insufficient.

| 排名 | 研究者 | 主证据论文 | 直接匹配 | 判定依据 |
| ---: | --- | --- | :---: | --- |
| 1 | [Yingzhong Tian](https://openalex.org/A5030713680) | [A Multimodal Tactile Sensor for Material Recognition, Force Measurement, and Slip Detection in Robotic Gripper](https://doi.org/10.1109/jsen.2026.3727996) · 2026-09-02 | 否 | 夹爪做了滑移检测与增力，现有证据没有确认多指手。 |
| 2 | [Matteo Grimaldi](https://openalex.org/A5009969525) | [SlipSense: Multimodal Tactile Learning for Low-Latency and Generalized Slip Detection](https://doi.org/10.48550/arxiv.2609.15910) · 2026-09-14 | 是 | 触觉滑移检测迁移到 Tesollo 灵巧手。 |
| 3 | [Roberto Calandra](https://openalex.org/A5002235575) | [Temporal Visuo-Tactile Learning for Dexterous Grasp Stability](https://doi.org/10.48550/arxiv.2610.10283) · 2026-10-07 | 是 | 多指手上用四个 Digit 360 验证触觉引导的重抓。 |
| 4 | [jiangyu Hu](https://openalex.org/A5135315253) | [Slip detection with combined tactile and visual information](https://www.sciencedirect.com/science/article/pii/S0924424726011477) · 2026-10-14 | 否 | GelSight 夹爪滑移分类，论文未展示多指手。 |
| 5 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 是 | 多指灵巧手用指尖振动估计滑移和滑移幅度。 |

## 复跑

`VECLIB_MAXIMUM_THREADS=1 .venv/bin/python benchmark_robotics_index.py --as-of 2026-11-28`

[原始计时、查询、排名与证据数据](robotics-index-run.json) · [索引刷新和网页启动说明](../README.md#recent-robotics-search)
