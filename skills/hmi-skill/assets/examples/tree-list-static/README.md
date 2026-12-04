# Static tree and row-template example

This self-contained source project demonstrates a nested static tree and `ui_list` / `list_view` rows rendered from a small reusable page template.

- `pages/home.tui` defines `tree.props.nodes` with nested `children`; the static tree does not use `parentId`.
- Runtime Lua `CLuaTreeUtil:setHelp` is a separate contract: its `CSelectHelp` columns remain positional `name,id,parentId,isforder,img` (at least five columns). Do not copy that table shape into static `props.nodes`.
- Both list controls use `templateUiCode: "row"`. Every row-data key matches a widget ID in `pages/row.tui`: `row_title` or `row_state`. During row-page creation, runtime assigns each matching widget's `value`; the label renders that value as text.
- The leaf template is 340×72. Project and page paths are relative to this directory. `device/local_hmi.json` is a disabled, zero-point built-in device skeleton that preserves the required device directory in file-only packages. There are no active devices, points, page bindings, media, or external service targets.

The preview is from the verified headless runtime page-render path. It demonstrates this static composition only; it is not evidence for Lua `setHelp`, animation, interaction, PLC, or device behavior.

![Verified static runtime render](preview.png)

`verification-summary.json` records the original runtime/designer hashes and exact scope, before the 2026-10-04 portability repair added the disabled device skeleton. That earlier render is not claimed as validation of the repaired package. The bundle intentionally excludes compiled XDP files and executables.
