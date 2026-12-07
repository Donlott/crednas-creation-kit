# Mounts editor

Choose **Mounts** from the main Module menu after opening GameData. Its editor opens in a separate window. Load English names, including the Ride and Skill banks, for localized mount and skill names.

Mounts and Classes share one Job.bin document. Apply edits in the mount window, then use the main **Save project** or **Export mod** commands. No second copy of Job.bin is exported. Class creation preserves mount edits.

- **Overview:** type, names/help keys, appearance flags, variation and duplicate-conversion references, food/taste preferences, unique/growth/value and renown fields.
- **Skill sets:** editable normal and upgraded pools; searchable named skill choices; add, replace, remove and reorder corresponding pairs. The preview enumerates reachable pairs over all 256 saved seed values. These counts describe the selector, not a guarantee of how frequently captures generate each seed.
- **Stats:** all ten native blocks and eleven stats per block. Unverified block semantics stay explicitly numbered.
- **Level item draws:** the five native Item.bin lottery references. These are not guaranteed stat bonuses.

Normal pool entries are alternatives used at bond 3–4. The upgraded pool is used at bond 5. This editor does not patch those unlock levels, bond thresholds or starting bond. Equal-size lists preserve pair alignment by position. Unequal lists are retained and can be edited directly; their preview displays actual reachable combinations instead of pretending they pair by index. Empty pools are allowed for engine placeholders and intentional removal of skills.

Changing a type’s lists can change the skill selected by an already-owned mount’s saved seed. Arbitrary skills may have conditions incompatible with mounts; test gameplay. Original files are not changed until an explicit export target is used, following CCK’s normal export workflow.

Buyable mounts reads pending mount data when refreshing its catalog. Refresh and re-export the full mod after pool changes. Existing priced/disabled offers may refer to removed variants and require resetting or updating their configuration. Game data and executable inputs are never bundled.

The **Bond progression** tab previews the live shared mount XP curve, including cumulative totals, and opens its existing Progression & Difficulty editor. **Open draw** opens the corresponding item lottery in Shop & Loot. Those editors require their source tables to be loaded.
