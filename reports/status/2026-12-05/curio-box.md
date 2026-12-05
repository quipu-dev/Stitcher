# 代码库状态：curio-box

- 语言：`typescript`
- 生成时间：2026-12-05T10:17:26+00:00
- Schema：`stitcher.status.v1`

## 概览

| 指标 | 数值 |
|---|---|
| 文件 | 61 |
| 符号 | 903 |
| 引用 | 1870 |
| 已解析引用 | 1032 |
| 解析率 | 55.2% |
| 测试文件 | 24 |
| 测试引用占比 | 28.7% |
| 环（全部边） | 0 |
| 环（value-only） | 0 |
| type/value 分边 | 是 |

## 发现

| 严重度 | 规则 | 对象 | 证据 | 建议 |
|---|---|---|---|---|
| warn | `god-class` | `ArtifactRepository` | `src/core/storage/artifact-repository.ts:31` | 类承担的职责过多，考虑拆分或提取协作对象；当前 22 个成员（阈值 20）。 |
| warn | `god-class` | `GalleryStorage` | `src/core/storage/fs-storage.ts:20` | 类承担的职责过多，考虑拆分或提取协作对象；当前 37 个成员（阈值 20）。 |
| warn | `god-file` | `src/components/common/SettingsModal.tsx` | `src/components/common/SettingsModal.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 486 行 / 1 个行为符号。 |
| warn | `god-file` | `src/core/engine/document-inliner.ts` | `src/core/engine/document-inliner.ts:1` | 文件承载的职责过多，考虑按职责拆分；当前 555 行 / 27 个行为符号。 |
| warn | `god-file` | `src/core/engine/tag-engine.ts` | `src/core/engine/tag-engine.ts:1` | 文件承载的职责过多，考虑按职责拆分；当前 543 行 / 6 个行为符号。 |
| warn | `god-file` | `src/core/storage/artifact-repository.ts` | `src/core/storage/artifact-repository.ts:1` | 文件承载的职责过多，考虑按职责拆分；当前 858 行 / 27 个行为符号。 |
| warn | `god-file` | `src/core/storage/fs-storage.ts` | `src/core/storage/fs-storage.ts:1` | 文件承载的职责过多，考虑按职责拆分；当前 267 行 / 34 个行为符号。 |
| warn | `god-file` | `src/features/gallery/components/ArtifactComposerModal.tsx` | `src/features/gallery/components/ArtifactComposerModal.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 454 行 / 1 个行为符号。 |
| warn | `god-file` | `src/features/gallery/components/AutoTagBatchModal.tsx` | `src/features/gallery/components/AutoTagBatchModal.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 428 行 / 2 个行为符号。 |
| warn | `god-file` | `src/features/inspector/ArtifactInspectorDrawer.tsx` | `src/features/inspector/ArtifactInspectorDrawer.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 737 行 / 1 个行为符号。 |
| warn | `god-file` | `src/features/stage/FullscreenStage.tsx` | `src/features/stage/FullscreenStage.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 499 行 / 3 个行为符号。 |
| warn | `god-file` | `src/features/studio/DarkroomStudio.tsx` | `src/features/studio/DarkroomStudio.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 579 行 / 1 个行为符号。 |
| warn | `unstable-hub` | `src/core/storage/artifact-repository.ts` | `src/core/storage/artifact-repository.ts:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| info | `orphan-export` | `workspace` | `src/core/engine/tag-provenance.ts:109` | 确认这些公开符号是否仍被使用；若无外部使用，考虑删除或降级为私有。 |

## 文件（按符号数）

| 文件 | 符号 | 行数 | 字节 |
|---|---|---|---|
| `src/types/index.ts` | 100 | 190 | 5492 |
| `src/core/engine/document-inliner.ts` | 49 | 555 | 19043 |
| `src/core/storage/fs-storage.ts` | 39 | 267 | 8373 |
| `src/core/engine/stack-tagger.ts` | 35 | 287 | 8057 |
| `src/core/engine/stack-rules.ts` | 34 | 183 | 5396 |
| `src/core/engine/tag-engine.ts` | 34 | 543 | 16910 |
| `src/core/storage/artifact-repository.ts` | 29 | 858 | 27967 |
| `src/test/mock-fs.ts` | 27 | 253 | 7261 |
| `src/components/common/Header.tsx` | 19 | 328 | 13743 |
| `src/core/engine/tag-provenance.ts` | 18 | 189 | 6423 |

## 类（按成员数）

| 类 | 文件 | 成员数 |
|---|---|---|
| `GalleryStorage` | `src/core/storage/fs-storage.ts` | 37 |
| `ArtifactRepository` | `src/core/storage/artifact-repository.ts` | 22 |
| `MemoryDirectoryHandle` | `src/test/mock-fs.ts` | 16 |
| `AlbumRepository` | `src/core/storage/album-repository.ts` | 9 |
| `MemoryFileHandle` | `src/test/mock-fs.ts` | 9 |
| `WorkspaceRepository` | `src/core/storage/workspace-repository.ts` | 5 |

## 接口（按字段数）

| 接口 | 文件 | 字段数 |
|---|---|---|
| `HeaderProps` | `src/components/common/Header.tsx` | 17 |
| `GallerySortBarProps` | `src/features/gallery/components/GallerySortBar.tsx` | 16 |
| `ArtifactInspectorDrawerProps` | `src/features/inspector/ArtifactInspectorDrawer.tsx` | 15 |
| `DarkroomStudioHeaderProps` | `src/features/studio/components/DarkroomStudioHeader.tsx` | 14 |
| `ArtifactBundleMeta` | `src/types/index.ts` | 12 |
| `ArtifactOverrides` | `src/test/fixtures.ts` | 12 |
| `SettingsModalProps` | `src/components/common/SettingsModal.tsx` | 12 |
| `AlbumDetailViewProps` | `src/features/albums/components/AlbumDetailView.tsx` | 11 |
| `AlbumTracklistProps` | `src/features/albums/components/detail/AlbumTracklist.tsx` | 11 |
| `CursorTokenInfo` | `src/core/engine/tag-engine.ts` | 11 |

## Fan-in（文件）

| 文件 | 引用数 |
|---|---|
| `src/types/index.ts` | 335 |
| `src/core/engine/tag-provenance.ts` | 66 |
| `src/core/engine/document-inliner.ts` | 57 |
| `src/core/storage/artifact-repository.ts` | 51 |
| `src/core/storage/fs-storage.ts` | 48 |
| `src/core/storage/idb.ts` | 44 |
| `src/core/engine/stack-tagger.ts` | 41 |
| `src/core/engine/tag-engine.ts` | 25 |
| `src/context/ToastContext.tsx` | 24 |
| `src/core/engine/asset-cache.ts` | 24 |

## Fan-in（符号）

| 符号 | 种类 | 文件 | 引用数 |
|---|---|---|---|
| `src/types/index#Artifact` | interface | `src/types/index.ts` | 80 |
| `src/types/index#AlbumMeta` | type_alias | `src/types/index.ts` | 47 |
| `src/types/index#ArtifactBundleMeta` | interface | `src/types/index.ts` | 47 |
| `src/types/index#AutoTagState` | interface | `src/types/index.ts` | 32 |
| `src/types/index#WorkspaceMeta` | interface | `src/types/index.ts` | 19 |
| `src/context/ToastContext#useToast` | function | `src/context/ToastContext.tsx` | 16 |
| `src/types/index#CommitLogEntry` | interface | `src/types/index.ts` | 14 |
| `src/core/engine/stack-tagger#StackTagHit` | interface | `src/core/engine/stack-tagger.ts` | 13 |
| `src/types/index#AutoTagRecord` | interface | `src/types/index.ts` | 12 |
| `src/core/engine/tag-provenance#normalizeTagKey` | function | `src/core/engine/tag-provenance.ts` | 11 |

## 无引用的公开符号（Top 20）

| 符号 | 文件 | 行 |
|---|---|---|
| `src/core/engine/tag-provenance#replaceAutoTagRecords` | `src/core/engine/tag-provenance.ts` | 109 |
| `src/core/storage/fs-storage#GalleryStorage` | `src/core/storage/fs-storage.ts` | 20 |
| `src/test/fixtures#makeArtifact` | `src/test/fixtures.ts` | 27 |
| `src/test/fixtures#makeManualAlbum` | `src/test/fixtures.ts` | 72 |
| `src/test/fixtures#makeSmartAlbum` | `src/test/fixtures.ts` | 83 |

## 说明

- 默认排除测试文件与测试引用；使用 `--include-tests` 可对比。
- 路径均为仓库相对路径；报告不包含主机绝对路径。
