# Local collaborator ranking results

192 OpenAlex works, 180 abstracts, and 975 distinct author IDs.

Strict Precision@5 is the fraction of five author cards with direct primary evidence.
The assistant labeled the pooled lead papers after inspecting the outputs.
The two original rankings use identical inputs and match their prior outputs.

| Query | BM25 | MiniLM | Hybrid + rerank |
| --- | ---: | ---: | ---: |
| dexterous-touch | 40% | 40% | 20% |
| slip-detection | 100% | 0% | 60% |
| visuotactile-learning | 0% | 40% | 100% |
| Macro average | 46.7% | 26.7% | 60.0% |

## dexterous-touch

Tactile feedback for dexterous in-hand object manipulation with an anthropomorphic robot hand

Hybrid candidate papers after deduplication: 44.

| Method | Rank | Author | Lead paper | Grade |
| --- | ---: | --- | --- | ---: |
| BM25 | 1 | [Tae‐Seong Kim](https://openalex.org/A5007373354) | [Dexterous Object Manipulation with an Anthropomorphic Robot Hand via Natural Hand Pose Transformer and Deep Reinforcement Learning](https://doi.org/10.3390/app13010379) (2022) | 1 |
| BM25 | 2 | [Ismael Espinoza Jaramillo](https://openalex.org/A5042782149) | [Dexterous Object Manipulation with an Anthropomorphic Robot Hand via Natural Hand Pose Transformer and Deep Reinforcement Learning](https://doi.org/10.3390/app13010379) (2022) | 1 |
| BM25 | 3 | [Jia Pan](https://openalex.org/A5076812698) | [TacGNN: Learning Tactile-Based In-Hand Manipulation With a Blind Robot Using Hierarchical Graph Neural Network](https://doi.org/10.1109/lra.2023.3264759) (2023) | 2 |
| BM25 | 4 | [Wang Wei Lee](https://openalex.org/A5011237753) | [TacGNN: Learning Tactile-Based In-Hand Manipulation With a Blind Robot Using Hierarchical Graph Neural Network](https://doi.org/10.1109/lra.2023.3264759) (2023) | 2 |
| BM25 | 5 | [Josie Hughes](https://openalex.org/A5032508996) | [ADAPT-Teleop: robotic hand with human matched embodiment enables dexterous teleoperated manipulation](https://doi.org/10.1038/s44182-025-00034-3) (2025) | 1 |
| MiniLM | 1 | [Shaowei Cui](https://openalex.org/A5055167945) | [TIT Hand: A Novel Thumb-Inspired Tactile Hand for Dexterous Fingertip Manipulation](https://doi.org/10.1109/tim.2024.3472894) (2024) | 2 |
| MiniLM | 2 | [Rui Wang](https://openalex.org/A5100431397) | [TIT Hand: A Novel Thumb-Inspired Tactile Hand for Dexterous Fingertip Manipulation](https://doi.org/10.1109/tim.2024.3472894) (2024) | 2 |
| MiniLM | 3 | [Nathan F. Lepora](https://openalex.org/A5015897265) | [Tactile Sensors for Friction Estimation and Incipient Slip Detection—Toward Dexterous Robotic Manipulation: A Review](https://doi.org/10.1109/jsen.2018.2868340) (2018) | 1 |
| MiniLM | 4 | [Mayuka Kojima](https://openalex.org/A5110764699) | [Project on Student Editorial Committee: Report on the 38th Annual Conference of the Robotics Society of Japan (Organized Session: Robot Manipulation Based on Visual and Tactile Sensing (1/2))](https://doi.org/10.7210/jrsj.39.242) (2021) | 0 |
| MiniLM | 5 | [Zhengbo Zou](https://openalex.org/A5001924431) | [Dexterous manipulation of construction tools using anthropomorphic robotic hand](https://doi.org/10.1016/j.autcon.2023.105133) (2023) | 1 |
| Hybrid + rerank | 1 | [Yang Yang](https://openalex.org/A5040102350) | [A Dexterous Robotic Hand With Cost-Effective Structure-Function Integrated Tactile Fingertip for Enhanced Grasping and Robotic Palpation](https://doi.org/10.1109/tim.2025.3635800) (2025) | 1 |
| Hybrid + rerank | 2 | [Ruichen Zhen](https://openalex.org/A5080207705) | [A Dexterous Robotic Hand With Cost-Effective Structure-Function Integrated Tactile Fingertip for Enhanced Grasping and Robotic Palpation](https://doi.org/10.1109/tim.2025.3635800) (2025) | 1 |
| Hybrid + rerank | 3 | [Xiaojie Niu](https://openalex.org/A5033028479) | [Feel Robot Feels: Tactile Feedback Array Glove for Dexterous Manipulation](https://doi.org/10.48550/arxiv.2603.28542) (2026) | 1 |
| Hybrid + rerank | 4 | [Qingwei Ben](https://openalex.org/A5094157157) | [Feel Robot Feels: Tactile Feedback Array Glove for Dexterous Manipulation](https://doi.org/10.48550/arxiv.2603.28542) (2026) | 1 |
| Hybrid + rerank | 5 | [Wang Wei Lee](https://openalex.org/A5011237753) | [TacGNN: Learning Tactile-Based In-Hand Manipulation With a Blind Robot Using Hierarchical Graph Neural Network](https://doi.org/10.1109/lra.2023.3264759) (2023) | 2 |

## slip-detection

Detecting incipient slip from a robot fingertip during grasping

Hybrid candidate papers after deduplication: 36.

| Method | Rank | Author | Lead paper | Grade |
| --- | ---: | --- | --- | ---: |
| BM25 | 1 | [Stephen James Redmond](https://openalex.org/A5013317847) | [A Slip Detection Algorithm for Rectilinear and Rotational Movements using the PapillArray Tactile Sensor](https://doi.org/10.36227/techrxiv.22651894.v1) (2023) | 2 |
| BM25 | 2 | [David Córdova Bulens](https://openalex.org/A5074319083) | [A Slip Detection Algorithm for Rectilinear and Rotational Movements using the PapillArray Tactile Sensor](https://doi.org/10.36227/techrxiv.22651894.v1) (2023) | 2 |
| BM25 | 3 | [Shengjie Yao](https://openalex.org/A5064578694) | [Design of a 3-D Tactile Sensing Array for Incipient Slip Detection in Robotic Dexterous Manipulation](https://doi.org/10.1109/tim.2024.3436064) (2024) | 2 |
| BM25 | 4 | [Jianping Yu](https://openalex.org/A5070950320) | [Design of a 3-D Tactile Sensing Array for Incipient Slip Detection in Robotic Dexterous Manipulation](https://doi.org/10.1109/tim.2024.3436064) (2024) | 2 |
| BM25 | 5 | [Qiang Wang](https://openalex.org/A5114422958) | [Robust Learning-Based Incipient Slip Detection Using the PapillArray Optical Tactile Sensor for Improved Robotic Gripping](https://doi.org/10.1109/lra.2023.3347141) (2023) | 2 |
| MiniLM | 1 | [Nathan F. Lepora](https://openalex.org/A5015897265) | [Slip Detection With a Biomimetic Tactile Sensor](https://doi.org/10.1109/lra.2018.2852797) (2018) | 1 |
| MiniLM | 2 | [Stephen James Redmond](https://openalex.org/A5013317847) | [Tactile Sensors for Friction Estimation and Incipient Slip Detection—Toward Dexterous Robotic Manipulation: A Review](https://doi.org/10.1109/jsen.2018.2868340) (2018) | 1 |
| MiniLM | 3 | [Loredana Zollo](https://openalex.org/A5024560524) | [Methods and Sensors for Slip Detection in Robotics: A Survey](https://doi.org/10.1109/access.2020.2987849) (2020) | 1 |
| MiniLM | 4 | [Rocco Antonio Romeo](https://openalex.org/A5045906561) | [Methods and Sensors for Slip Detection in Robotics: A Survey](https://doi.org/10.1109/access.2020.2987849) (2020) | 1 |
| MiniLM | 5 | [Jasper Wollaston James](https://openalex.org/A5063138929) | [Slip Detection With a Biomimetic Tactile Sensor](https://doi.org/10.1109/lra.2018.2852797) (2018) | 1 |
| Hybrid + rerank | 1 | [Stephen James Redmond](https://openalex.org/A5013317847) | [A Slip Detection Algorithm for Rectilinear and Rotational Movements using the PapillArray Tactile Sensor](https://doi.org/10.36227/techrxiv.22651894.v1) (2023) | 2 |
| Hybrid + rerank | 2 | [David Córdova Bulens](https://openalex.org/A5074319083) | [A Slip Detection Algorithm for Rectilinear and Rotational Movements using the PapillArray Tactile Sensor](https://doi.org/10.36227/techrxiv.22651894.v1) (2023) | 2 |
| Hybrid + rerank | 3 | [Nathan F. Lepora](https://openalex.org/A5015897265) | [Slip Detection With a Biomimetic Tactile Sensor](https://doi.org/10.1109/lra.2018.2852797) (2018) | 1 |
| Hybrid + rerank | 4 | [Jasper Wollaston James](https://openalex.org/A5063138929) | [Slip Detection With a Biomimetic Tactile Sensor](https://doi.org/10.1109/lra.2018.2852797) (2018) | 1 |
| Hybrid + rerank | 5 | [Qiang Wang](https://openalex.org/A5114422958) | [Robust Learning-Based Incipient Slip Detection Using the PapillArray Optical Tactile Sensor for Improved Robotic Gripping](https://doi.org/10.1109/lra.2023.3347141) (2023) | 2 |

## visuotactile-learning

Learning dexterous manipulation policies by combining camera observations and touch

Hybrid candidate papers after deduplication: 44.

| Method | Rank | Author | Lead paper | Grade |
| --- | ---: | --- | --- | ---: |
| BM25 | 1 | [Qi Ye](https://openalex.org/A5052177334) | [DexRepNet++: Learning Dexterous Robotic Manipulation With Geometric and Spatial Hand-Object Representations](https://doi.org/10.1109/tro.2026.3651669) (2026) | 1 |
| BM25 | 2 | [Lin Shao](https://openalex.org/A5100566831) | [DexRepNet++: Learning Dexterous Robotic Manipulation With Geometric and Spatial Hand-Object Representations](https://doi.org/10.1109/tro.2026.3651669) (2026) | 1 |
| BM25 | 3 | [Jitendra Malik](https://openalex.org/A5121066509) | [PTLD: Sim-to-real Privileged Tactile Latent Distillation for Dexterous Manipulation](https://doi.org/10.48550/arxiv.2603.04531) (2026) | 1 |
| BM25 | 4 | [Michael Kaess](https://openalex.org/A5014216861) | [PTLD: Sim-to-real Privileged Tactile Latent Distillation for Dexterous Manipulation](https://doi.org/10.48550/arxiv.2603.04531) (2026) | 1 |
| BM25 | 5 | [Jeannette Bohg](https://openalex.org/A5021676288) | [DexForce: Extracting Force-Informed Actions From Kinesthetic Demonstrations for Dexterous Manipulation](https://doi.org/10.1109/lra.2025.3568318) (2025) | 1 |
| MiniLM | 1 | [Pieter Abbeel](https://openalex.org/A5049349154) | [ViTaMIn: Learning Contact-Rich Tasks Through Robot-Free Visuo-Tactile Manipulation Interface](https://doi.org/10.48550/arxiv.2504.06156) (2025) | 2 |
| MiniLM | 2 | [Qi Ye](https://openalex.org/A5052177334) | [DexRepNet++: Learning Dexterous Robotic Manipulation With Geometric and Spatial Hand-Object Representations](https://doi.org/10.1109/tro.2026.3651669) (2026) | 1 |
| MiniLM | 3 | [Yuzhe Qin](https://openalex.org/A5060146466) | [From One Hand to Multiple Hands: Imitation Learning for Dexterous Manipulation From Single-Camera Teleoperation](https://doi.org/10.1109/lra.2022.3196104) (2022) | 1 |
| MiniLM | 4 | [Roberto Calandra](https://openalex.org/A5002235575) | [On the Importance of Tactile Sensing for Imitation Learning: A Case Study on Robotic Match Lighting](https://doi.org/10.1109/lra.2026.3677716) (2026) | 2 |
| MiniLM | 5 | [Mark R. Cutkosky](https://openalex.org/A5046683404) | [DexForce: Extracting Force-Informed Actions From Kinesthetic Demonstrations for Dexterous Manipulation](https://doi.org/10.1109/lra.2025.3568318) (2025) | 1 |
| Hybrid + rerank | 1 | [Cewu Lu](https://openalex.org/A5010726528) | [FBI: Learning Dexterous In-hand Manipulation with Dynamic Visuotactile Shortcut Policy](https://doi.org/10.48550/arxiv.2508.14441) (2025) | 2 |
| Hybrid + rerank | 2 | [Yijin Chen](https://openalex.org/A5012827589) | [FBI: Learning Dexterous In-hand Manipulation with Dynamic Visuotactile Shortcut Policy](https://doi.org/10.48550/arxiv.2508.14441) (2025) | 2 |
| Hybrid + rerank | 3 | [Rui Lv](https://openalex.org/A5067476038) | [ViTacWorld: Scaling Visuo-Tactile World Models for Contact-Rich Robot Manipulation](https://doi.org/10.48550/arxiv.2607.22530) (2026) | 2 |
| Hybrid + rerank | 4 | [suting ni](https://openalex.org/A5130981548) | [ViTacWorld: Scaling Visuo-Tactile World Models for Contact-Rich Robot Manipulation](https://doi.org/10.48550/arxiv.2607.22530) (2026) | 2 |
| Hybrid + rerank | 5 | [Yashraj Narang](https://openalex.org/A5043295239) | [TacSL: A Library for Visuotactile Sensor Simulation and Learning](https://doi.org/10.1109/tro.2025.3547267) (2025) | 2 |
