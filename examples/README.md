# 示例

本目录只放**合成示例**，用于说明数据格式；不含任何游戏原文或译文。

## 三列翻译表

```csv
键值,原文,译文
[Section].Key,Source text,译文
```

## 日记断行

源文（单条 `Lines[i]`，≤500 GBK 字节）：

```
这是一段很长的日记正文，需要在合适的位置插入断点，避免引擎按固定行宽切行时出现空白。
```

断行后（每行 12 字 @18px，断点写作 ` &n `）：

```
这是一段很长的日记正文，需要 &n 在合适的位置插入断点， &n 避免引擎按固定行宽切行时 &n 出现空白。
```

> 真实项目中，断行由 `scripts/journal_wrap.py` 自动完成，不要手写。

## 地图覆盖

```ini
[LevelInfo0]
Title=示例地图名

[OnScreenMessage0]
Text[0]=示例屏幕消息
```

> `Objectives=`、`Message=" "`、`Message=triggered` 等非文本槽不要翻译。
