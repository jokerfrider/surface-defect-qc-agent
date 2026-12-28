# QC Agent 运行说明

本目录是去除本机密钥与历史产物后的可运行程序。

## Windows 双击启动

双击本目录的 `启动网页演示.cmd`。程序会启动本地服务，并在服务就绪后自动打开浏览器；关闭启动时出现的命令行窗口即可停止服务。

## 目录

```text
agent/
├── models/best.pt          # YOLOv8n 权重
├── src/                    # 检测、规则、报告、校验与流水线
├── server/                 # FastAPI、会话、工具适配与智能体编排
├── scripts/                # 网页启动与单图命令行入口
├── web/index.html          # 单文件前端
├── config.yaml             # 模型、图片、输出与报告配置
├── rules.yaml              # 风险权重、定级与处置规则
├── requirements.txt        # Python 依赖
└── .env.example            # 可选 DeepSeek 密钥模板
```

## 启动网页

```bash
python scripts/start_web.py
```

服务启动后，浏览器会自动打开当前页面。程序优先使用 8010；若端口已被占用则继续尝试后续端口。

## 单图检测

```bash
python -m scripts.run_one --image /path/to/image.jpg --provider template
```

默认使用离线模板。启用 `agent` 模式或 `llm` 通道时，会读取环境变量 `DEEPSEEK_API_KEY`。请勿在公开仓库或压缩包中放置真实密钥。

## 可选样例目录

`config.yaml` 默认从 `data/val/` 读取网页快速示例。该目录为空或不存在时，上传与检测功能不受影响。
