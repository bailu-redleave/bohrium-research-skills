# 科研资料入库、版本管理与归档领域规范（Domain Rules）

## 1. 六维治理要素
1. **文件类型与大小**：扩展名、字节数、可读状态。
2. **元数据与出处（`field_provenance`）**：项目编号、年份、数据类型、DOI/标识、保存期限与访问范围，逐项注明来源（`content` / `admin_note` / `companion_table` / `filename_only` / `missing_unverified`）。
3. **目录层级**：记录原始 `directory_tier` 与规范归档路径 `<project_id>/<year>/<data_type>/<canonical_filename>`。
4. **内容哈希去重**：基于全文件 SHA-256 聚类；同哈希簇仅保留 1 个主本（`archive_canonical`），其余副本标 `dedup_pointer_only` 并指向 `duplicate_of`。
5. **版本关系与差异**：旧版本以 `archive_superseded_version` 留存，新版本标注 `supersedes` 与 `version_diff_summary`，强制无环且不覆盖。
6. **权限与异常处理**：保留八进制权限 `permissions_octal`，损坏/空/加密文件进入 `quarantine` 并在 `exceptions[]` 诚实登记。

## 2. 不可变与可回滚保障
- `/input/` 全程只读，SHA-256 前后零变化。
- `/app/output/verify_archive.py` 复算全部落盘文件哈希；`/app/output/rollback_archive.py` 支持干跑预览与安全清理落盘副本。
