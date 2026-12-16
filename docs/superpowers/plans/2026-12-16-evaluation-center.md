# Evaluation Center Implementation Plan

**Goal** 在本机界面按题集运行并复查结果。
**Architecture** FastAPI 提供固定入口，复用现有检索、方案对照、级联评分，后台单批执行，前端轮询，原始报告只读。
**Tech Stack** Python、unittest、原生 HTML/CSS/JS、Edge。

- [ ] tests/test_evaluation_center.py 覆盖目录、鉴权边界、离线检索、方案汇总、异常、历史和复核。用 python -m unittest discover -s tests -p test_evaluation_center.py 先确认缺少入口。
- [ ] evals/dashboard.py 实现数据适配和判分。app/api/evaluations.py 提供运行、停止、报告和复核，在 app/api/main.py 挂载路由。重跑上述测试。
- [ ] tests/evaluation_smoke.cjs 覆盖导航、选题、离线执行、查看证据、付费确认、窄屏。frontend/index.html 接入独立脚本和样式。验证旧问答与新页面。
- [ ] README.md 补运行和指标说明。python -m unittest discover -s tests 全量通过后检查 Git 范围和本地历史读取。
