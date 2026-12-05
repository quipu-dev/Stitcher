# ADR-003：移除 message bus 与 pyneedle

## 状态

Accepted · 2026-12-05

## 背景

`stitcher-common/bus.py` 把 PyNeedle 的 `bus`、`I18NFactoryOperator`、`OverlayOperator`、`Nexus` 组装成全局单例，用于 CLI 输出与 i18n。它不是消息总线，而是一个全局渲染层。

成本：

- 36 个源码文件 import needle/bus；122 个 L 键；68 个 i18n JSON；
- `stitcher-common` 在包导入时就会拉起 needle，污染所有下游；
- PyNeedle 的大部分 API 对 AI 与新人都不直观，增加上下文成本；
- 测试断言依赖 `SpyBus` 与 `SemanticPointer`，把“意图验证”绑在渲染实现上。

## 决策

1. 移除 `pyneedle` / `needle` / `stitcher-common.bus` 依赖。
2. CLI 输出改为 `logging` + 一个薄 `ui.py`（`typer.echo` / `rich`）。
3. i18n 若仍需保留，改为普通 `messages.py` 字典；不保留 Operator/Nexus 抽象。
4. 测试改为断言返回值、退出码、输出结构，不再断言 `L` 指针。
5. 作为独立、机械的提交执行；不与其他重构混合。

## 后果

- `import stitcher` 不再隐式加载 needle；包边界变干净。
- 失去分层 i18n 与 Overlay 机制；当前只有中文/英文两套 CLI 文案，影响可控。
- 测试会变少一层间接性，断言更直接。

## 备选方案

- **保留并封装**：把 bus 包成一个内部模块。问题是仍保留 68 个资源文件与 Operator 抽象，AI 上下文成本不降。
- **替换为最小 i18n 库**：引入新依赖，收益不足以抵消迁移成本。
