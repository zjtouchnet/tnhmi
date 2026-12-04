# Runtime Widget Schemas Actual

This directory follows the organization style of `doc/widget_schemas`, but the content here is based on actual runtime-facing properties from the current codebase.

Data sources:

- `src/editor/WidgetDefaults.cpp`
- `assets/config/widget_default_props.json`
- `src/editor/bcg_chart_gauge/BCGChartGaugeCatalog.cpp`
- `src/workspace/ControlPropertiesDialog.cpp`
- `src/workspace/CommonOtherPropertiesPage.cpp`

Rules:

- Only properties recognized by the current code are documented here.
- This schema set is a clean standard model for runtime creation.
- `chart` uses the real storage model: `widgetType = chart`, with `bcg.commandKey` selecting the BCG chart variant.
- Gauge controls are emitted as separate schemas by real `widgetType`.
- `propertyDefs` are flattened into dot paths such as `textStyle.size`.
- `optionalPropertyDefs` are supported fields that are not always written by default, such as `rightLevel`.
