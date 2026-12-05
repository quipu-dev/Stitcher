# T0 spike 报告：TypeScript 能不能装进 Stitcher 的地图

> 目的：在写 `stitcher-lang-ts` 之前，用真实仓库验证三件事——  
> (1) TS 的模块/符号解析能不能稳定落到 Stitcher 的三张表；  
> (2) 代价有多大（时间/内存/覆盖率）；  
> (3) Python 那套 `LanguageAdapter + Linker` 的假设在 TS 上还成不成立。

代码：[`spike.mjs`](./spike.mjs) · 说明：[`README.md`](./README.md)  
原始结果：`out/formsight/`、`out/curio-box/`（`summary.md` 可直接读）

---

## 0. 结论（TL;DR）

1. **能装进去，而且比预期便宜。** FormSight（330 个代码文件 / 3,111 符号 / 7,510 引用）冷跑 **2.4 秒**，峰值堆内存 **385 MB**；curio-box（85 文件 / 966 符号）**1.6 秒 / 225 MB**。
2. **解析质量足够可用。** 非外部模块说明符的内部解析率：FormSight **99.9%**、curio-box **96.7%**（7 个未解析里 6 个是 Vite `?raw` 资源）；非外部 import 绑定的内部解析率：**96.4% / 98.0%**。barrel 重导出和 default export 都解析到了原始声明，而不是 barrel 本身。
3. **`LanguageAdapter.parse(file, content)` 不够用。** TS 必须先加载整个 project（`load` 占 0.56–0.82 秒），解析必须能读 `tsconfig`/`paths`/workspace。适配器需要工作区级生命周期，linker 需要语言级 `Resolver`。
4. **TypeScript 暴露了 Python 模型缺的三个维度：**  
   - **value vs type**：35–38% 的引用是 type-only；FormSight 的“11 文件环”在去掉 type 边后只剩 **2 文件**（`registry ↔ queries`）。  
   - **test vs production**：测试贡献了 15%（FormSight）到 29%（curio-box）的引用。  
   - **asset vs symbol**：`?raw`、JSON 不是符号，不能按模块解析失败处理。
5. **不该先上 SCIP。** 这个量级 ts-morph 完全够；SCIP 的价值在“多语言/超大仓库/CI 快照”，不在“单仓库状态”。
6. **status 可以先于 refactor 落地。** 这次 spike 已经能产出 God file / God class / fan-in / 环 / 解析覆盖率；它不能替代的是“改写”。

---

## 1. 实验设置

| 项 | FormSight | curio-box |
|---|---|---|
| 形态 | Preact + Vite，单 tsconfig | React + Vite，`@/` 别名，Vitest |
| 代码文件 | 330（`.ts/.tsx`） | 85 |
| 源码行数（约） | 38,385 | 18,954 |
| 测试文件 | 46 | 24 |
| 模块说明符 | 1,236 | 311 |
| import 绑定 | 2,646 | 759 |
| JSX 标签 | 720 | 245 |
| 调用表达式 | 8,915 | 5,077 |

工具：Node 24 + `ts-morph` 28 + TypeScript 5.9.3。  
方法：`new Project({ tsConfigFilePath })` 加载整个 program；只投影项目内代码文件；逐文件收集模块/类/接口/类型/函数/变量符号；引用只收集 import / export / JSX / type / heritage / 内部 call；模块级 SCC 用 Tarjan，分别计算“全部边”和“去掉 type-only 边”。

---

## 2. 结果总览

| 指标 | FormSight | curio-box |
|---|---:|---:|
| files | 330 | 85 |
| symbols | 3,111 | 966 |
| references | 7,510 | 2,624 |
| module specifiers（内部/外部/未解析） | 937 / 298 / 1 | 203 / 101 / 7 |
| import bindings（内部/外部/未解析） | 1,887 / 689 / 70 | 346 / 406 / 7 |
| **非外部模块解析率** | **99.9%** | **96.7%** |
| **非外部绑定解析率** | **96.4%** | **98.0%** |
| type-only 引用占比 | 35.3% | 37.7% |
| 测试文件 / 测试引用占比 | 13.9% / 14.8% | 28.2% / 28.7% |
| 环（全部边） | 2 组，最大 11 文件 | 0 |
| 环（value-only） | 1 组，最大 2 文件 | 0 |
| load / symbols / refs / total (ms) | 822 / 252 / 1,360 / **2,447** | 565 / 158 / 859 / **1,587** |
| 峰值堆内存 | **385 MB** | **225 MB** |

### 符号构成

| kind | FormSight | curio-box |
|---|---:|---:|
| module | 330 | 85 |
| function | 504 | 122 |
| variable | 223 | 109 |
| interface | 286 | 79 |
| type_alias | 42 | 21 |
| class | 12 | 8 |
| method | 57 | 84 |
| property | 1,647 | 456 |
| constructor | 9 | 2 |
| accessor | 1 | 0 |

### 引用构成

| kind | FormSight | curio-box |
|---|---:|---:|
| import | 2,646 | 759 |
| type | 1,938 | 850 |
| call（内部目标） | 1,945 | 762 |
| jsx | 720 | 245 |
| export | 222 | 2 |
| heritage | 39 | 6 |

---

## 3. 六个判断的验证

### 判断 1：TS 必须先加载整个 project，逐文件解析不够

**成立。**

- `load_ms`：FormSight 822ms，curio-box 565ms。这是“建 program + 读 tsconfig + 装载依赖”的成本。
- 别名解析必须依赖 `tsconfig.paths`：curio-box 有 **325 条 `@/` import**，解析成功 **319 条（98.2%）**；剩下 6 条全部是 `?raw` 资源。
- barrel 解析必须依赖 `getExportedDeclarations()`：FormSight 的 `../config/plans` 导入被解析到 `config/plans/types.ts` 与 `registry.ts` 的原始声明，而不是 `index.ts`。
- default export 也走通了：curio-box 的 `import App from './App'` 解析到 `src/App#App`。

**结论**：`LanguageAdapter.parse(abs_path, content)` 这个逐文件签名不足以承载 TS。需要 `prepare(paths)` / `close()` 这样的工作区生命周期，或者把解析交给一个持有 `Project` 的 `LanguageService`。

### 判断 2：TS 的解析率足够支撑“地图”

**成立，且好于预期。**

- FormSight 的非外部模块说明符 **937/938 = 99.9%** 解析到项目内文件；唯一的 1 个未解析是边角情况。
- import 绑定层面，非外部 **1,887/1,957 = 96.4%**；未解析的 70 个全部是 JSON 资源导入。
- curio-box 的非外部绑定 **346/353 = 98.0%**；7 个未解析 = 6 个 `?raw` + 1 个 JSON。
- 492/720 的 JSX 标签能解析到内部组件（其余主要是 `lucide-react` 等外部图标，以及少量属性访问组件）。

**结论**：解析率不是瓶颈。真正的瓶颈是“把 asset import 和 symbol import 分开”，以及“type-only 边怎么记”。

确定性：同一项目连续两次冷跑，`files.json` / `symbols.json` / `references.json` 的 SHA-256 完全一致（时间戳只在 `summary.json` 里）。

### 判断 3：这个量级不需要 SCIP

**成立。**

- 330 文件 / 38k LOC 全量 type-aware 跑完 **2.4 秒**；85 文件 **1.6 秒**。
- 没有用到增量、没有缓存、没有并行。
- SCIP 会引入第二套工具链（Node + protobuf + 批处理快照），但在这个规模上换不来数量级的收益。

**结论**：TS 的“眼”用 ts-morph 就够；SCIP 留作未来的 `IndexSource` 实现，用于超大仓库/多语言/CI 快照。

### 判断 4：type 与 value 必须分开记边

**成立，而且会改变结论。**

FormSight 的模块图：

- **全部边**：2 组环，最大 **11 个文件**（analytics / canvas / cardContract / registry / storage / theme 缠在一起）。
- **去掉 type-only 边**：1 组环，最大 **2 个文件**——`src/core/registry.ts ↔ src/storage/db/queries.ts`。

这 11 文件里大量是 `import type`（例如 `theme.ts → settings.ts`、`cardContract.ts → schema.ts`、`analytics → schema.ts`）。对重构来说：

- 11 文件环看起来像“必须大拆”，但其中大部分可以用 `import type` / 类型下沉消掉；
- 真正的运行时环只有 `registry ↔ queries`，这才需要改依赖方向。

**结论**：`references` 必须有 `is_type_only`（或 `edge_kind=type|value`），并且环检测要能按边类型过滤。Python 模型里没有这个维度。

### 判断 5：测试代码必须先被标记，否则指标会失真

**成立。**

- FormSight：46/330 文件是测试，贡献 1,114/7,510 引用（14.8%）。
- curio-box：24/85 文件是测试，贡献 754/2,624 引用（28.7%）。

测试里的 `expect`/`it`/`describe` 调用（curio 有 846 次）会把“未解析调用”和“fan-out”整体拉偏；测试对 UI 组件的引用也会把组件的 fan-in 抬高。

**结论**：`files` 要有 `is_test`（或 `role`）字段；status/metrics 默认排除测试，或单独出报告。FormSight 自己的 `check-ts-smells.mjs` 已经在做这个分流，说明这个需求是真实的。

### 判断 6：schema 需要加字段，但不需要改主键模型

**成立。**

这次投影实际用到的字段，现有 `SymbolRecord` / `ReferenceRecord` 都没有：

- symbol：`exported`、`is_default`、`is_type_only`、更细的 `kind`（interface/type_alias/enum/namespace/property）、`signature_text`（TS 类型签名）。
- reference：`module_specifier`、`imported_name`、`local_name`、`is_type_only`、`resolution`（relative/alias/package/asset）。
- file：`language`、`package_name`、`tsconfig`、`is_test`。

主键模型（SURI + `canonical_fqn`）可以保留，但 `canonical_fqn` 的语义要从“Python 点分导入路径”改成“语言相关的规范名”。TS 用 `path#logical` 是可行的。

---

## 4. spike 才暴露出来的问题

### 4.1 Vite 的 `?raw` / `?url` / `?worker` 不是模块

curio-box 的 7 个未解析里 6 个是：

```
@/test/fixtures/stack/plain.html?raw
@/test/fixtures/stack/raw-webgl.html?raw
...
```

TS 的模块解析器不认识 query 后缀。适配器必须先剥离 `?query` / `#hash`，再按“资源导入”分类，而不是记成 unresolved。

### 4.2 JSON 导入是 asset，不是符号

FormSight 有 70 个 `import enUS from './locales/en-US.json'`。它们解析到了文件，但没有符号；如果按“未解析绑定”统计，会把覆盖率从 96.4% 拉到 71.3%。

**结论**：`references` 需要 `resolution = asset` 这一档，并且 status 的覆盖率应排除 asset。

### 4.3 fan-in 被“类型契约”主导

FormSight 的 fan-in 第一名是 `src/types/index#Point`（289 次），第二名才是 `Button`（189 次）；curio-box 前四名全是 `src/types/index` 里的 interface/type（`Artifact` 85、`ArtifactBundleMeta` 50、`AlbumMeta` 49、`AutoTagState` 37）。

这意味着：

- 如果按“被引用次数”排序找“核心模块”，你会一直找到类型文件；
- 行为核心要看 **value-only fan-in**（`Button`、`useCardTranslation`、`mock-fs` 的 `makeArtifact`）。

**结论**：fan-in/fan-out 必须能按边类型拆分，否则“架构热点”会被类型定义淹没。

> 补充：`call_internal_pct` 只有 21.8%（FormSight）/ 15%（curio-box），这不是解析失败。未解析的调用主要是 `t`（i18n 翻译函数）、`expect`/`it`/`describe`（Vitest 全局）、`Math.*`、`useState`/`useEffect`（框架 API）和 DOM/Canvas API。内部调用 1,945 / 762 次才是图里真正有意义的边；这个比例是代码形态的属性，不是覆盖率缺陷。

### 4.4 interface 的成员数不是“上帝类”

FormSight 成员最多的“类”其实是：

- `QuestionData`（interface，182 个属性）
- `HitResult`（interface，112 个属性）

它们是数据契约，不是职责过多的类。真正的 class 候选是：

- `SystemRepository`（30 个成员）
- `I18nManager`（15）、`AdaptiveEngine`（15）、`InvertedCardIndex`（14）、`SystemDomainRegistry`（12）

**结论**：“God class”指标必须按 `kind` 分开；interface 应该用“字段数/嵌套深度”另一套阈值。

### 4.5 箭头函数组件被记成 `variable`

FormSight 有 223 个 `variable` 符号，其中大量是 `const Foo = () => ...` 组件；`function` 只有 504 个。要算“组件复杂度”（hooks 数、JSX 深度、props 数），必须识别“变量初始化器是函数/箭头函数”，并把它标成 `component`/`function`。

### 4.6 你已有的 God File 脚本和符号视角是互补的，不是重复的

FormSight 的 `check_god_files.py`（SLOC + import + 函数数 + hooks 的复合分）Top 15，和这次“按符号数”的 Top 15，**只有 2 个重合**（`TrainingShell.tsx`、`importExport.ts`）。

- SLOC 视角抓到：`useTrainingSession.ts`（385 SLOC / 14 hooks）、`CalibrationView.tsx`、`PlanTrainingView.tsx` 等“组件内部复杂度”；
- 符号视角抓到：`schema.ts`（80 个符号）、`settings.ts`（53）、`repository.ts`（39）等“模块职责密度”；
- 图视角还能给出两者都给不出的：`settings.ts` 同时是 53 符号 + 319 fan-in 的“不稳定中心”。

**结论**：Stitcher 不该复刻 `check_god_files.py`；它应该提供“符号/图”这一层，和行级启发式并列。

同样，FormSight 的 `check_imports.py` 只解析相对导入，处理不了 `@/` 别名和 barrel。curio-box 的 325 条别名导入、FormSight 的 42 个 barrel，都是它看不见的；这次 spike 分别解析到 98.2% 和原始声明。

---

## 5. 对 Stitcher 架构的结论

### 5.1 需要的工作区生命周期

```
LanguageService:
  prepare(workspace) -> None      # 建 program / 读 tsconfig / 加载包
  parse(path) -> (symbols, refs)  # 逐文件投影（可复用 program）
  resolve(ref) -> target_id|None  # 语言级解析（可选，懒执行）
  close() -> None
```

Python 可以用现有实现填一个“逐文件 + 全局 SQL linker”的 `LanguageService`；TS 用 ts-morph 填。这样 `LanguageAdapter` 不被推翻，只是被包一层。

### 5.2 Linker 要变成 per-language

现有 `Linker` 是一条 SQL：`references.target_fqn = symbols.canonical_fqn`。这是 Python 的特例。TS 的解析必须在适配器里完成（读 tsconfig、走 TS resolver），然后写出已解析的 `target_id`。  
保留 SQL linker 作为“最后兜底”即可，不要把它当成通用模型。

### 5.3 “全量 type-aware”在这个量级是可行的，但要“跑完就退”

2.4 秒 / 385 MB 对于 CLI 完全可以接受。但如果要做常驻 TUI/daemon，385 MB 的常驻堆不可接受。  
建议：**每次 status 启动 → 加载 → 投影 → 写 `index.db` / JSON → 退出**；查询走 SQLite，不把 ts-morph 留在内存里。

### 5.4 status 可以先做，refactor 可以后做

这次 spike 已经能产出：

- 文件/符号/引用三张表；
- God file（按符号数）、God class（按成员数）、fan-in/fan-out；
- 模块环（全部边 / value-only）；
- 解析覆盖率与未解析样本。

这些正好是“代码库状态”v1 的内容。TS 重构（move/rename）可以等 status 验证完再做。

---

## 6. 局限

1. **不是增量**：每次冷跑；没有按文件哈希跳过。
2. **没有本地符号引用**：只收集 import/export/JSX/type/heritage/内部 call；闭包、对象属性、局部变量引用没有计入，fan-in 会偏低。
3. **没有组件级指标**：hooks 数、JSX 深度、props 数、state 数都没算；`variable` 组件未分类。
4. **解析边角**：动态 `import()`、`export =`、namespace 合并、`?raw`/`?url`、JSON、`node_modules` 的 workspace 包，只做了最小处理。
5. **内存**：385 MB 是 Node 堆；如果仓库更大（>100k LOC），需要分片或增量。
6. **没有金标准对照**：没有逐符号和 `tsc --noEmit` / `findReferences` 做全量比对；只做了抽样（barrel、default、别名、环边）验证。

---

## 7. 下一步（T1 的范围建议）

1. **协议**：给 `LanguageAdapter` 加 `prepare/close`（或引入 `LanguageService`）；给 `ReferenceRecord` 加 `module_specifier`、`imported_name`、`is_type_only`、`resolution`；给 `FileRecord` 加 `language`、`is_test`。
2. **TS 适配器**：把 spike 的投影逻辑产品化（`stitcher-lang-ts`），先只做 parse + 模块图，不做 refactor。
3. **status v1**：在 FormSight、curio-box、yantra 上跑；输出 JSON + Markdown；指标按 value-only 与 test/production 分开。
4. **验收**：
   - 单仓库 40k LOC 冷跑 < 5 秒；
   - 非外部绑定解析率 > 95%（排除 asset）；
   - 环检测与 value-only 环可复现；
   - 输出在两次运行间字节级稳定（确定性）。

如果 T1 的验收通过，再决定是否做 TS 的 `plan/scaffold`（move/rename 生成 ts-morph 脚本）。
