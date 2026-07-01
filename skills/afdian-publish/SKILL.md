# 爱发电文章发布

> 一键发布文章到爱发电（ifdian.net），Playwright 浏览器自动化

## 脚本

```
world-corner-blog/scripts/publish_afdian.py
```

## 用法

```powershell
# MD 文件发布
python scripts/publish_afdian.py article.md

# AI 选题+起草+发布
python scripts/publish_afdian.py "选题标题"

# 仅赞助者可见
python scripts/publish_afdian.py article.md --visibility patrons
```

## 平台模块

```
world-corner-blog/scripts/platforms/afdian.py
```

Cookie 存储在 `~/.claude/platform-cookies.json` → `afdian.auth_token`
