# Lua API examples V2 source

Each JSON file in this directory owns one published Lua owner (or `global.json`).
Records are keyed by the exact `apiId` and exported `signature`. The upstream
Designer repository owns `src/editor/lua/build_lua_api_examples_v2.py` and the
`assets/help/lua` help sources; that generator is not part of this portable skill.
Skill maintenance imports explicitly reviewed records through
`scripts/maintainer/refresh_lua_catalogs.py`, following the approved-source rules
in [source authority](../../../references/project/source-authority.md).
Do not assume the consumer must rebuild the help or replace curated records
with an unreviewed full export.
