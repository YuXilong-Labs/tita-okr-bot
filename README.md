# tita-okr-bot

> 自动为 [Tita](https://www.tita.com) 创建月度 OKR 的 Python 脚本。  
> 登录、获取用户信息、填写 OKR 全自动完成，只需维护一个 YAML 配置文件。

## 功能特性

- **自动登录**：明文账号密码经 AES-256-ECB 加密后登录，无需手动管理 Cookie
- **全动态获取**：`user_id`、`org_id`、`name`、头像等从登录后的页面自动提取
- **YAML 配置驱动**：所有 OKR 内容（目标、KR、权重、信心指数）集中在 `okr_config.yaml`
- **Dry-run 预览**：`--dry-run` 模式可在提交前完整预览内容
- **支持多账号**：修改配置中的登录凭据即可切换账号

## 文件说明

```
tita-okr-bot/
├── create_monthly_okr.py   # 主脚本
├── crypto.py               # AES-256-ECB 加密/解密工具
├── okr_config.yaml         # 个人 OKR 配置（含登录凭据，勿提交！）
├── okr_config.example.yaml # 配置示例（可提交，已去除真实凭据）
├── requirements.txt        # Python 依赖
└── README.md
```

## 快速开始

### 1. 安装依赖

```bash
pip3 install -r requirements.txt
```

### 2. 配置账号和 OKR 模板

复制示例配置并填入自己的信息：

```bash
cp okr_config.example.yaml okr_config.yaml
```

编辑 `okr_config.yaml`：

```yaml
account:
  login:
    username: "你的手机号或邮箱"
    password: "你的密码"

objectives:
  - name: 高标准交付业务需求
    okrClassify: 1  # 1=承诺型, 2=愿景型
    weight: 50
    krs:
      - name: 需求交付不逾期
        weight: 30
        confidenceIndex: 9
      # ... 更多 KR
```

> **安全提示**：`okr_config.yaml` 中含有登录密码，已被 `.gitignore` 排除，请勿提交到公开仓库。

### 3. 预览（推荐先运行）

```bash
python3 create_monthly_okr.py --year 2026 --month 3 --dry-run
```

### 4. 实际提交

```bash
python3 create_monthly_okr.py --year 2026 --month 3
```

## 命令行参数

| 参数 | 说明 | 示例 |
|------|------|------|
| `--year` | 年份（必填） | `--year 2026` |
| `--month` | 月份 1-12（必填） | `--month 3` |
| `--dry-run` | 预览模式，不实际提交 | `--dry-run` |
| `--config` | 指定配置文件路径 | `--config my_okr.yaml` |

## OKR 配置说明

| 字段 | 说明 |
|------|------|
| `okrClassify` | 目标类型：1=承诺型，2=愿景型 |
| `weight`（目标级） | 目标权重，所有目标之和需 = 100 |
| `weight`（KR 级） | KR 权重，同一目标下所有 KR 之和需 = 100 |
| `confidenceIndex` | 信心指数 1-10，默认 8 |

## 加密原理

Tita 登录接口使用 AES-256-ECB 加密传输账号密码，`crypto.py` 实现了对应的加密逻辑。  
密钥来自 Tita 前端 JS（公开可见），脚本在每次运行时自动完成加密，**无需手动处理**。

## 免责声明

本项目仅供个人效率提升使用，请勿用于批量操作或违反 Tita 使用条款的场景。
