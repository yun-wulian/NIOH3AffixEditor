# Affix table dump

The dumper reads the installed Nioh 3 archives without modifying game files or
the running process. For game version 2.0.0.2 it joins these data sources:

- affix definitions: `archive_03.bin`, entry `758` (`0xD8` bytes per record)
- effect definitions: `archive_03.bin`, entry `278` (`0x70` bytes per record)
- skill definitions: `archive_03.bin`, entry `917` (`0x94` bytes per record)
- Simplified Chinese affix text: `archive_17.bin`, entry `557`
- Simplified Chinese skill text: `archive_17.bin`, entry `491`
- Simplified Chinese buff text: `archive_17.bin`, entry `365`
- item definitions: `archive_03.bin`, entry `235` (`0x1A0` bytes per record;
  item ID at `+0x152`, name hash at `+0x68`)

Run from the repository root:

```powershell
python .\tools\dump_affix_names.py dump-affixes `
  --archive-dir "C:\Program Files (x86)\Steam\steamapps\common\Nioh3\archive" `
  --baseline-csv .\Resources\affix_id_table.csv `
  --output-csv .\Resources\affix_id_table.csv
```

The baseline preserves already-instantiated names for existing IDs. New IDs are
resolved through the current effect table, then through skill or buff parameter
tables when the localized name contains a placeholder. The command reports
record counts, unresolved mappings, changed existing mappings, new IDs, and any
remaining template markers.

For version 2.0.0.2 the verified result is:

- 3,609 total affix IDs
- 3,297 existing mappings unchanged
- 312 new mappings
- 0 unresolved mappings
- 0 unexpanded localization templates

## Item and underworld-skill reference tables

The same tool can dump item IDs and the skill IDs accepted by the editor's
underworld-skill field. Simplified Chinese localization entries are detected by
grouping archive entries with identical hash sets and selecting the Simplified
Chinese member of each language group.

```powershell
python .\tools\dump_affix_names.py dump-reference-tables `
  --archive-dir "C:\Program Files (x86)\Steam\steamapps\common\Nioh3\archive" `
  --output-json .\reference_tables_diagnostics.json `
  --item-output-csv .\Resources\item_id_table.csv `
  --skill-output-csv .\Resources\underworld_skill_table.csv
```

For version 2.0.0.2 the verified output contains 2,541 named item IDs and 865
named skill IDs. Empty, `DUMMY`, and `UNUSED` records are excluded. The skill
definition does not expose a field that reliably marks only skills eligible for
the underworld slot, so the skill CSV intentionally contains every named skill
as a searchable candidate. All 18 underworld skill IDs observed in the test
save resolve to the expected Simplified Chinese names.
