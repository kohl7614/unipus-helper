# U校园自动化助手

U校园(u.unipus.cn)英语课程自动学习+做题工具。架构与防风控模式沿袭
[优学院作业助手](reference/ulearning-helper/README.md)(同作者参考项目),Windows 环境。

## 快速开始

```bash
python -m pip install playwright requests   # 环境已有 playwright 时可跳过
python uc.py login          # 首次:弹出浏览器人工登录,自动固化 Cookie 30 天
python uc.py recon          # 挂机抓包+逆向(浏览器里手动打开课程单元)
python uc.py study --unit 1 # 课件学习进度自动化(心跳模拟+断点续跑)
python uc.py quiz --unit 1  # 单元测验做题(默认 dry-run → docs/quiz_review.md)
python uc.py quiz --unit 1 --commit   # 真实提交(确认 review 后,间隔 30~50s 防风控)
python uc.py status         # 进度概览
python dashboard.py         # Web 面板 → http://127.0.0.1:8765
```

## 配置(config.json,首次运行自动生成)

| 字段 | 说明 |
| --- | --- |
| `course_id` | 课程 ID(recon 后从课程页 URL 提取) |
| `llm.providers` | AI 兜底(GLM 优先/DeepSeek 兜底,填 `api_key` 启用;全空则跳过 LLM 题) |
| `pace` | 防风控节奏(默认保守值,勿调快) |

## 纪律

- 登录态存 `browser_data/`(勿删);Cookie 固化 30 天,失效重跑 `uc login`
- 所有真实写操作默认 dry-run;`--commit` 才提交
- 状态断点在 `docs/state.json`,任何时刻杀进程重启可续跑
- 执行日志:`docs/progress.md`(决策/坑/修复)、`docs/logs/`
- 开发需求与设计:`docs/U校园启动提示词.md`、`docs/design.md`;recon 结论:`docs/recon.md`
