# Surface Defect Detection and QC Report Generation Agent

面向表面缺陷检测、风险判定和质检报告生成的本地运行项目。项目使用 YOLOv8 完成缺陷检测，并结合规则评估、可溯源事实表以及离线模板或大模型生成质检报告。

## 主要功能

- 基于 YOLOv8 检测表面缺陷
- 支持缺陷类别、数量、位置、面积和置信度统计
- 根据规则计算风险等级并生成处置建议
- 支持离线模板报告和 DeepSeek 报告
- 提供 FastAPI 网页演示
- 支持单张图片命令行检测
- 生成 Markdown 报告、事实表和运行记录

## 安装依赖

首次运行前，在项目根目录执行：

```powershell
pip install -r requirements.txt
```

建议使用虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## 启动网页

### Windows 双击启动

双击项目根目录中的：

```text
启动网页演示.cmd
```

程序会启动本地服务，并在服务就绪后自动打开浏览器。关闭启动时打开的命令行窗口即可停止服务。

### 命令行启动

在项目根目录执行：

```powershell
python scripts/start_web.py
```

服务默认使用 `8010` 端口。如果该端口被占用，程序会继续尝试后续端口。

## 如何提交待检测图片

### 方式一：网页直接上传（推荐）

使用网页检测时，**不需要把图片放在项目目录中的固定位置**。

启动网页后，直接在页面上选择本地图片即可。支持以下格式：

```text
JPG、JPEG、PNG、BMP
```

例如，图片可以位于：

```text
D:\缺陷图片\sample.jpg
D:\实验数据\crazing_001.png
C:\Users\用户名\Pictures\test.bmp
```

程序会自动把上传图片保存到运行结果目录：

```text
results/<会话编号>/input.<扩展名>
```

因此，日常使用网页时不需要创建 `data/val` 目录，也不需要手工复制图片。

### 方式二：命令行检测任意图片

使用命令行时，图片同样可以放在电脑上的任意位置。在项目根目录执行：

```powershell
python -m scripts.run_one --image "D:\缺陷图片\sample.jpg" --provider template
```

例如：

```powershell
python -m scripts.run_one --image "D:\实验数据\crazing_001.jpg" --provider template
```

PowerShell 中建议给包含空格或中文字符的路径添加双引号。

### 方式三：网页快速示例（可选）

如果希望在网页中显示“快速示例”，可以手工创建：

```text
data/val/
```

然后将 JPG 图片放入该目录。快速示例目前只读取 `.jpg` 文件。

文件名采用以下格式：

```text
<缺陷类别>_<编号>.jpg
```

支持的缺陷类别包括：

```text
crazing
inclusion
patches
pitted_surface
rolled-in_scale
scratches
```

例如：

```text
data/val/crazing_1.jpg
data/val/inclusion_1.jpg
data/val/patches_1.jpg
data/val/pitted_surface_1.jpg
data/val/rolled-in_scale_1.jpg
data/val/scratches_1.jpg
```

每个缺陷类别可以放置多张图片；网页快速示例会为每个类别选择一个示例。

`data/val/` 是可选功能。该目录不存在或内容为空时，网页上传和检测功能仍然可以正常运行。

## 输出文件

检测结果默认保存在：

```text
results/
```

每个检测任务使用独立的会话目录，通常包含：

```text
results/<会话编号>/
├── input.jpg       # 上传的原始图片
├── report.md       # 生成的质检报告
├── facts.json      # 检测事实与统计数据
└── trace.json      # 运行过程记录
```

具体文件会根据检测通道和运行模式有所不同。

## 报告生成模式

### 离线模板模式

默认使用离线模板生成报告，不需要 API Key：

```text
provider=template
```

### DeepSeek 模式

如果需要使用 DeepSeek 生成报告：

1. 将 `.env.example` 复制为 `.env`；
2. 在 `.env` 中填写真实的 API Key：

```dotenv
DEEPSEEK_API_KEY=your_real_key_here
```

3. 在 `config.yaml` 中将报告通道设置为 `llm`，或者在支持的地方指定 `--provider llm`。

真实 `.env` 文件已被 `.gitignore` 排除，不应提交到 GitHub。

## 项目结构

```text
.
├── models/
│   └── best.pt             # YOLOv8n 模型权重
├── scripts/
│   ├── run_one.py          # 单图命令行入口
│   └── start_web.py        # 网页服务入口
├── server/
│   ├── app.py              # FastAPI 服务
│   ├── agent.py            # 智能体编排
│   ├── sessions.py         # 会话管理
│   └── tools.py            # 工具适配
├── src/
│   ├── detector.py         # 缺陷检测
│   ├── rules.py            # 风险规则
│   ├── report.py           # 报告生成与校验
│   └── providers/          # 模板和 LLM 报告通道
├── web/
│   └── index.html          # 网页界面
├── config.yaml             # 模型、输入和输出配置
├── rules.yaml              # 风险权重和处置规则
├── requirements.txt        # Python 依赖
├── .env.example            # 环境变量模板
├── .gitignore              # Git 忽略规则
└── 启动网页演示.cmd         # Windows 一键启动脚本
```

## 注意事项

- 网页检测可直接上传 JPG、JPEG、PNG 和 BMP 图片。
- `data/val/` 只用于可选的网页快速示例，不是必须使用的输入目录。
- 不要将真实 API Key、个人隐私图片或客户数据提交到公开仓库。
- 大模型报告应视为辅助生成内容，最终质检结论仍需结合原始图片和规则结果核验。
