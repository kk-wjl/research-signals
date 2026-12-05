# 近期机器人论文找人实验

OpenAlex 取数时间为 2026-11-28 19:23 UTC。论文发布日期按 OpenAlex 记录筛选，范围为 2026-05-28 至 2026-11-28，含首尾。部分结果是预印本或先行在线发表的版本。

每条查询的三个方法使用同一批实时候选，按 OpenAlex ID 和 DOI 去重。BM25 和向量都使用论文标题和可用摘要，向量使用 CPU 上的 MiniLM 精确余弦相似度。混合分数用 RRF，随后按任务证据和文献类型重排。三组使用同样的作者聚合，每张卡有不同的主证据论文。

Precision@5 是有直接论文证据的前五张作者卡数量除以 5。按查询声明的条件检查各方法前五的并集，同一页论文在同一查询下使用相同判定。两篇 OpenAlex 缺摘要的论文通过原出版方补核。只看论文合著证据，无法确认个人具体贡献、当前职位或合作意愿。此轮是三条开发诊断，检查输出后修正了综述信号和预抓调整的识别，没有独立标注员。

| 查询 | 去重候选数 | BM25 | 向量 | 混合＋任务重排 |
| --- | ---: | ---: | ---: | ---: |
| 抓取中尽早检测滑移 | 45 | 2/5 | 3/5 | 2/5 |
| 真机抓取不稳或失败后重抓 | 45 | 0/5 | 1/5 | 2/5 |
| 多指手上的触觉滑移检测或重抓 | 80 | 3/5 | 2/5 | 3/5 |
| 平均 Precision@5 | | 33.3% (5/15) | 40.0% (6/15) | 46.7% (7/15) |

## 抓取中尽早检测滑移

> I want to talk to a researcher who detects early slipping from tactile signals during a robotic grasp, before the object falls.

原始研究须用触觉信号检测机器人抓取或接触中的滑移。离线验证也算，单独做材料或传感器响应测试不计。

| 方法 | 排名 | 推荐研究者 | 依据论文 | 直接匹配 | 判定依据 |
| --- | ---: | --- | --- | :---: | --- |
| BM25 | 1 | [Yeonguk Yu](https://openalex.org/A5073816488) | [Learning Tactile-Aware Hand Representations from Human Hand-Object Interaction Data](https://arxiv.org/html/2610.27995v1) · 2026-10-20 | 是 | 在 Revo2 真手上用触觉数据评估滑移检测。 |
| BM25 | 2 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 是 | 用灵巧手指尖振动信号估计是否滑移及滑移大小。 |
| BM25 | 3 | [Mika Pihlajamäki](https://openalex.org/A5015417004) | [Distributed Micropneumatic Sensors for Soft Robots to Detect Touch and Pose](https://doi.org/10.1002/adrr.70186) · 2026-10-14 | 否 | 检测手指姿态和物体接触，未报告滑移检测。 |
| BM25 | 4 | [Thomas Fazokas](https://openalex.org/A5055154197) | [Potentials and limitations of RoboSkin: a MEMS pressure sensor based tactile sensing solution](https://doi.org/10.1007/s00502-026-01455-0) · 2026-09-29 | 否 | RoboSkin 技术综述，介绍了滑移检测应用。 |
| BM25 | 5 | [Yanjin Tang](https://openalex.org/A5064943108) | [Cellulose-Based Gels for Intelligent Tactile Electronic Skin: From Materials Design to Dexterous Robotic Manipulation](https://doi.org/10.3390/gels12111002) · 2026-11-03 | 否 | 纤维素凝胶电子皮肤综述。 |
| 向量 | 1 | [jiangyu Hu](https://openalex.org/A5135315253) | [Slip detection with combined tactile and visual information](https://www.sciencedirect.com/science/article/pii/S0924424726011477) · 2026-10-14 | 是 | 在机器人抓取与提起的数据上用 GelSight 和视觉训练滑移分类器，尚无在线时延验证。 |
| 向量 | 2 | [Aghil Yousefi‐Koma](https://openalex.org/A5019618228) | [A flexible piezoresistive tactile measurement system with hierarchical event-driven signal processing for real-time incipient slip detection and localization](https://www.sciencedirect.com/science/article/pii/S0263224126034913) · 2026-11-04 | 是 | 机器人指尖阵列定位早期滑移，并做了闭环抓取稳定实验。 |
| 向量 | 3 | [Yingzhong Tian](https://openalex.org/A5030713680) | [A Multimodal Tactile Sensor for Material Recognition, Force Measurement, and Slip Detection in Robotic Gripper](https://doi.org/10.1109/jsen.2026.3727996) · 2026-09-02 | 是 | 负载逐渐增加引起滑移，夹爪检测后自动增大抓力。 |
| 向量 | 4 | [Subin Im](https://openalex.org/A5123642499) | [Trends in Tactile Feedback-based Grasp Intelligence and Applications in Precision Manufacturing](https://doi.org/10.7736/jkspe.026.00069) · 2026-11-01 | 否 | 触觉抓取趋势综述。 |
| 向量 | 5 | [Togzhan Syrymova](https://openalex.org/A5018925947) | [VarTip: Skin-Inspired Multimodal Variable Friction Sensor for Robotics](https://doi.org/10.1109/jsen.2026.3718717) · 2026-08-05 | 否 | 传感器可以感受滑移引起的振动，公开摘要的量化实验集中在纹理分类。 |
| 混合＋任务重排 | 1 | [Togzhan Syrymova](https://openalex.org/A5018925947) | [VarTip: Skin-Inspired Multimodal Variable Friction Sensor for Robotics](https://doi.org/10.1109/jsen.2026.3718717) · 2026-08-05 | 否 | 传感器可以感受滑移引起的振动，公开摘要的量化实验集中在纹理分类。 |
| 混合＋任务重排 | 2 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 是 | 用灵巧手指尖振动信号估计是否滑移及滑移大小。 |
| 混合＋任务重排 | 3 | [Juwesh Binong](https://openalex.org/A5005357864) | [Design and Testing of Different Sensor Electrode Grids for Tactile Sensing](https://doi.org/10.1109/lsens.2026.3707945) · 2026-07-08 | 否 | 比较电极结构在不同载荷下的响应，现有摘要未证实抓取中检测滑移。 |
| 混合＋任务重排 | 4 | [Matteo Grimaldi](https://openalex.org/A5009969525) | [SlipSense: Multimodal Tactile Learning for Low-Latency and Generalized Slip Detection](https://doi.org/10.48550/arxiv.2609.15910) · 2026-09-14 | 是 | 融合压阻阵列和加速度计估计滑移，报告检测时延和真实手上的迁移。 |
| 混合＋任务重排 | 5 | [Hexin Li](https://openalex.org/A5008873722) | [Bioinspired Rheological Sensing for Robotic Liquid Identification in Sealed Containers via Ultrafast Incipient Slip Detection](https://doi.org/10.1002/adma.73955) · 2026-07-06 | 否 | 用滑移敏感指尖感受容器内液体振荡，实验目标是识别液体。 |

## 真机抓取不稳或失败后重抓

> Who used tactile feedback to regrasp an object after a failed pickup or unstable grip on a physical robot?

原始研究须在真机用触觉反馈对抓取不稳或失败进行调整或重试。抬起前检测到接触不良后重抓也算。

| 方法 | 排名 | 推荐研究者 | 依据论文 | 直接匹配 | 判定依据 |
| --- | ---: | --- | --- | :---: | --- |
| BM25 | 1 | [Wen Sin Lor](https://openalex.org/A5133367941) | [Shake to Learn: Dynamic Interrogation of Hidden Object Physics for Robotic Manipulation with Physical Reservoir Computing](https://doi.org/10.48550/arxiv.2609.20970) · 2026-09-17 | 否 | 用摇晃响应估计质心并指导后续重抓，未说明以原抓取失败或不稳作为触发条件。 |
| BM25 | 2 | [Nima Fazeli](https://openalex.org/A5031338070) | [Exploring Proximity and Tactile Sensing for Robotic Manipulation](https://doi.org/10.48550/arxiv.2611.03489) · 2026-11-02 | 否 | 触觉与距离传感用于预抓调整、取物和插入，未展示不稳或失败后的重抓。 |
| BM25 | 3 | [Zuhao Ge](https://openalex.org/A5043002448) | [Bench2Dex: Benchmarking Visuo-Tactile Bimanual Dexterous Manipulation Across Dexterous Hands](https://doi.org/10.48550/arxiv.2609.15726) · 2026-09-14 | 否 | 仿真基准，未展示实机失败重抓。 |
| BM25 | 4 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 否 | 真机触觉策略和滑移估计相关，摘要未展示失败后的重抓过程。 |
| BM25 | 5 | [Kiyanoush Nazari](https://openalex.org/A5023942210) | [Tactile-Guided Robot Learning: From Representation Learning to Foundation Models](https://doi.org/10.48550/arxiv.2610.20134) · 2026-10-14 | 否 | 触觉引导机器人学习综述。 |
| 向量 | 1 | [Jean-Philippe Roberge](https://openalex.org/A5019399641) | [Shape-Based Extrapolation of Contact Patterns to Support Tactile Regrasping](https://doi.org/10.20965/jrm.2026.p0740) · 2026-06-20 | 否 | 用触觉外推接触区域、估计抓取成功率，未在现有证据中展示失败或不稳后于真机重抓。 |
| 向量 | 2 | [Nima Fazeli](https://openalex.org/A5031338070) | [Exploring Proximity and Tactile Sensing for Robotic Manipulation](https://doi.org/10.48550/arxiv.2611.03489) · 2026-11-02 | 否 | 触觉与距离传感用于预抓调整、取物和插入，未展示不稳或失败后的重抓。 |
| 向量 | 3 | [Roberto Calandra](https://openalex.org/A5002235575) | [Temporal Visuo-Tactile Learning for Dexterous Grasp Stability](https://doi.org/10.48550/arxiv.2610.10283) · 2026-10-07 | 是 | 真机用视觉与触觉预测抓取稳定性，预测不稳时在抬起前重抓。 |
| 向量 | 4 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 否 | 真机触觉策略和滑移估计相关，摘要未展示失败后的重抓过程。 |
| 向量 | 5 | [Sadeq H. Bakhy](https://openalex.org/A5040387725) | [A review of adaptive intelligence in tactile sensing robotic hands for human centered dexterous control](https://doi.org/10.1007/s44245-026-00275-y) · 2026-05-28 | 否 | 综述，没有新的实机重抓实验。 |
| 混合＋任务重排 | 1 | [Roberto Calandra](https://openalex.org/A5002235575) | [Temporal Visuo-Tactile Learning for Dexterous Grasp Stability](https://doi.org/10.48550/arxiv.2610.10283) · 2026-10-07 | 是 | 真机用视觉与触觉预测抓取稳定性，预测不稳时在抬起前重抓。 |
| 混合＋任务重排 | 2 | [Jean-Philippe Roberge](https://openalex.org/A5019399641) | [Shape-Based Extrapolation of Contact Patterns to Support Tactile Regrasping](https://doi.org/10.20965/jrm.2026.p0740) · 2026-06-20 | 否 | 用触觉外推接触区域、估计抓取成功率，未在现有证据中展示失败或不稳后于真机重抓。 |
| 混合＋任务重排 | 3 | [Daniel Seita](https://openalex.org/A5041660944) | [When Does Touch Matter? Charting the Vision-Interaction Gap in Cluttered Dexterous Grasping](https://doi.org/10.48550/arxiv.2609.24068) · 2026-09-21 | 是 | LEAP Hand 用交互反馈拒绝接触不良的抓取，并在抬起前重抓。 |
| 混合＋任务重排 | 4 | [Nima Fazeli](https://openalex.org/A5031338070) | [Exploring Proximity and Tactile Sensing for Robotic Manipulation](https://doi.org/10.48550/arxiv.2611.03489) · 2026-11-02 | 否 | 触觉与距离传感用于预抓调整、取物和插入，未展示不稳或失败后的重抓。 |
| 混合＋任务重排 | 5 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 否 | 真机触觉策略和滑移估计相关，摘要未展示失败后的重抓过程。 |

## 多指手上的触觉滑移检测或重抓

> Find researchers who worked on tactile slip detection or regrasping on a multi-finger robot hand in the last six months.

原始研究须在灵巧手或明确的多指手上验证触觉滑移检测或反应式重抓。普通夹爪和指型未确认的结果不计。

| 方法 | 排名 | 推荐研究者 | 依据论文 | 直接匹配 | 判定依据 |
| --- | ---: | --- | --- | :---: | --- |
| BM25 | 1 | [Roberto Calandra](https://openalex.org/A5002235575) | [Temporal Visuo-Tactile Learning for Dexterous Grasp Stability](https://doi.org/10.48550/arxiv.2610.10283) · 2026-10-07 | 是 | 四个 Digit 360 装在多指手上，真机验证触觉引导的重抓。 |
| BM25 | 2 | [Mika Pihlajamäki](https://openalex.org/A5015417004) | [Distributed Micropneumatic Sensors for Soft Robots to Detect Touch and Pose](https://doi.org/10.1002/adrr.70186) · 2026-10-14 | 否 | 确实是三指软夹爪，任务是姿态、接触与物体识别。 |
| BM25 | 3 | [Zuhao Ge](https://openalex.org/A5043002448) | [Bench2Dex: Benchmarking Visuo-Tactile Bimanual Dexterous Manipulation Across Dexterous Hands](https://doi.org/10.48550/arxiv.2609.15726) · 2026-09-14 | 否 | 跨灵巧手仿真基准，未报告针对滑移检测或反应式重抓的实验。 |
| BM25 | 4 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 是 | 在灵巧多指手上采集指尖振动并估计滑移。 |
| BM25 | 5 | [Daniel Seita](https://openalex.org/A5041660944) | [When Does Touch Matter? Charting the Vision-Interaction Gap in Cluttered Dexterous Grasping](https://doi.org/10.48550/arxiv.2609.24068) · 2026-09-21 | 是 | 在 LEAP Hand 上用指尖触觉等交互信号，对不良接触触发重抓。 |
| 向量 | 1 | [jiangyu Hu](https://openalex.org/A5135315253) | [Slip detection with combined tactile and visual information](https://www.sciencedirect.com/science/article/pii/S0924424726011477) · 2026-10-14 | 否 | GelSight 夹爪滑移分类，原文未展示多指手。 |
| 向量 | 2 | [Yingzhong Tian](https://openalex.org/A5030713680) | [A Multimodal Tactile Sensor for Material Recognition, Force Measurement, and Slip Detection in Robotic Gripper](https://doi.org/10.1109/jsen.2026.3727996) · 2026-09-02 | 否 | 报告夹爪滑移检测和闭环增力，现有证据不支持多指手。 |
| 向量 | 3 | [Aghil Yousefi‐Koma](https://openalex.org/A5019618228) | [A flexible piezoresistive tactile measurement system with hierarchical event-driven signal processing for real-time incipient slip detection and localization](https://www.sciencedirect.com/science/article/pii/S0263224126034913) · 2026-11-04 | 是 | 原文确认用五指假肢手做真实闭环稳定实验，有逐指滑移定位与抓力调整。 |
| 向量 | 4 | [Sadeq H. Bakhy](https://openalex.org/A5040387725) | [A review of adaptive intelligence in tactile sensing robotic hands for human centered dexterous control](https://doi.org/10.1007/s44245-026-00275-y) · 2026-05-28 | 否 | 综述，没有新的多指手滑移或重抓实验。 |
| 向量 | 5 | [Matteo Grimaldi](https://openalex.org/A5009969525) | [SlipSense: Multimodal Tactile Learning for Low-Latency and Generalized Slip Detection](https://doi.org/10.48550/arxiv.2609.15910) · 2026-09-14 | 是 | 滑移检测器零样本迁移到 Tesollo 灵巧手。 |
| 混合＋任务重排 | 1 | [Yingzhong Tian](https://openalex.org/A5030713680) | [A Multimodal Tactile Sensor for Material Recognition, Force Measurement, and Slip Detection in Robotic Gripper](https://doi.org/10.1109/jsen.2026.3727996) · 2026-09-02 | 否 | 报告夹爪滑移检测和闭环增力，现有证据不支持多指手。 |
| 混合＋任务重排 | 2 | [Matteo Grimaldi](https://openalex.org/A5009969525) | [SlipSense: Multimodal Tactile Learning for Low-Latency and Generalized Slip Detection](https://doi.org/10.48550/arxiv.2609.15910) · 2026-09-14 | 是 | 滑移检测器零样本迁移到 Tesollo 灵巧手。 |
| 混合＋任务重排 | 3 | [Jeffrey Ichnowski](https://openalex.org/A5005587345) | [VibeAct: Vibration to Actions for Contact-Rich Reactive Robot Dexterity](https://doi.org/10.48550/arxiv.2606.27344) · 2026-06-25 | 是 | 在灵巧多指手上采集指尖振动并估计滑移。 |
| 混合＋任务重排 | 4 | [Roberto Calandra](https://openalex.org/A5002235575) | [Temporal Visuo-Tactile Learning for Dexterous Grasp Stability](https://doi.org/10.48550/arxiv.2610.10283) · 2026-10-07 | 是 | 四个 Digit 360 装在多指手上，真机验证触觉引导的重抓。 |
| 混合＋任务重排 | 5 | [Togzhan Syrymova](https://openalex.org/A5018925947) | [VarTip: Skin-Inspired Multimodal Variable Friction Sensor for Robotics](https://doi.org/10.1109/jsen.2026.3718717) · 2026-08-05 | 否 | 公开摘要未展示安装在多指手上的滑移检测或重抓。 |

## 复跑

`.venv/bin/python benchmark_recent_robotics.py --as-of 2026-11-28` 会重新请求该时间窗内的 OpenAlex 结果。索引更新后候选可能变动。[本次排名和评估底稿](recent-robotics-run.json) 保存了本次结果和证据摘要。
