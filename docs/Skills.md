# Skills

Choose **Skills**, select a source file and search by identifier or readable name. Primary and auxiliary sources remain distinct, including when they contain the same identifier.

The editor exposes numeric values, flags, stat modifiers, vectors, reference lists and grouped conditions. Numeric controls enforce their storage bounds; lists and condition groups retain their nesting. Unknown codes remain raw.

## Read effects and activation conditions

**Overview**, **Effects** and **Conditions** include live readings of the current values, including edits you have not applied yet. Known numeric fields have explanations beside their controls. The original numbers remain editable; interpretations do not rewrite or normalize them.

The **Interpretation** tab brings together the record's role, direct effect, two numeric condition checks, timing and non-neutral stat modifiers. Its component list follows attached/granted helpers and shows separate burst alternates and combat-art upgrades. Select a component and choose **Open selected component**, or double-click it, to inspect its actual record. These links do not mean every effect is active together. Sources remain distinct; a missing component requires its source file to be loaded.

For example, the type-0 Guardian's Duty entry associated with **Teach Guardian** is a grant wrapper. Its damage modifier is in a linked effect. Buccar's innate Guardian's Duty is a separate **type-10** definition. Check the SID, role and links when several entries share one displayed name.

| Field | Reading |
| --- | --- |
| Effect operation + parameters | Operation 25 with `[90]` scales damage to 90%; `[80]` means a 20% reduction. Incoming/outgoing meaning depends on context. |
| Flat combat/unit modifiers | `0` is neutral; Hit `10` means +10 Hit. Physical and magic attack are separate channels. |
| Multipliers | `1` is neutral, `0.5` means half, `1.5` means 150%. |
| Condition operands | In these fields, values up to 1000 are literals. Higher selectors include Luck (1005), current HP (1012) and random rolls (1016–1018). These selectors do not apply universally to effect parameters. |
| Condition comparison | 0: disabled, 1: =, 2: ≠, 3: ≤, 4: ≥, 5: <, 6: >. A roll from 0–199 below Luck gives a nominal Luck/2 percent chance, including half-percentage points for odd Luck. |
| Maximum stacks | A limit where the effect supports stacking; not the final stat cap. Accelerate uses +1 Speed × 10; Accelerate+ uses +2 × 5. |
| Expiry events / lifetime | Event selectors and a counter, not a universal turn count. `[3]` does not mean three turns. |
| Description arguments | Display wording only; changing them does not change mechanical strength. |

Interpretations are based on research of FW **1.00**. Operand/comparison decoding and positive percentage-healing rounding were checked in native code; most effect/stat labels were inferred by comparing descriptions and records. Timing stages, recipient roles and expiry events remain context-dependent. Probable growth bonuses are marked **inferred**; the separate unknown signed-stat block stays raw. Bit meanings, random-choice weights, stack refresh behavior and unrecognized codes remain unresolved. The readings explain data rather than certify in-game behavior.

## Duplicate or create a variant

1. Open your original data and optionally load the English message folder with **English names…**.
2. Select the skill you want to use as a template. On **Overview**, choose **Duplicate / create variant…**, or **Create + variant…** for a passive upgrade.
3. Enter a unique `SID_` identifier. Optionally enter a private English name and description. Blank text fields reuse the source messages. Custom text applies only to the new skill.
4. Adjust the supported shortcuts: damage taken percentage, Hit bonus or an existing weapon condition. For a personal passive, **Convert to an equippable passive** changes its category and priorities and removes its simple personal-skill-nullification condition. Other conditions remain intact.
5. Choose **Create variant**. All supported fields remain editable in the normal skill tabs afterward.
6. Assign the new SID through a learning list or another appropriate character, class or item field. Creating a definition alone does not grant it to anyone. Save a project, then export a mod to a separate folder.

For **Guardian’s Duty+**, duplicate Guardian’s Duty, enable the passive **+** and **equippable** options, and set damage taken to **80**. This means taking 80% of the incoming damage: a 20% reduction. The damage shortcut is enabled only for the recognized single incoming-damage multiplier. Its matching description argument is updated alongside the effect value.

For **Blade Man**, duplicate Hatchet Man, select **Sword** as its weapon condition and keep the **Hit bonus** at **10**. Give the variant its own English name and description. Enable the equippable option if that is how you want to assign it. The original axe skill remains unchanged.

The shortcuts edit existing effect mechanisms; they do not implement new engine behavior. A duplicate copies all current supported field values, including unsaved edits. Linked helper skills remain shared rather than being duplicated recursively. A source with an explicit icon keeps it; otherwise the variant uses a known generic skill icon, which you can change under its normal fields.

### Passive upgrades and testing

The **+** preset sets the passive name suffix and learning/equipment priorities. It does not write a combat-art upgrade pointer. Entering a private name overrides the name suffix, so include `+` in that name yourself.

An independently named variant is not guaranteed to replace its template automatically. Learning behavior, equipment eligibility, stacking, linked effects and save compatibility require in-game testing. Review helper links before changing them: the copied skill may still depend on the original helpers.

## Names, descriptions and export

Use **Edit variant text…** to change a new skill's private English text. Custom descriptions are literal text; enter the final numbers and wording you want displayed. They are not automatically regenerated after later effect edits.

Exporting custom English text requires your original English `Skill.msbt.zst` (or uncompressed `Skill.msbt`). Load its folder through **English names…**. The exporter appends private message IDs to a copy of that bank and writes it beside the edited skill table in the mod. Existing message IDs, indexes and texts stay intact. Other language banks are not generated.

Keep the original data and message bank when reopening projects. If you also use a separate mod that replaces the Skill message bank, its changes need to be merged; one bank cannot automatically override both versions. Missing templates or conflicting/unowned output files stop export before it writes anything.

## References and removal

Pickers include newly created SIDs and available English names. **Used by** lists supported current assignments and links from loaded data. Open a selected use to navigate to its record or learning/progression entry.

**Remove new skill** deletes a definition created in the current project after checking loaded references. Original records cannot be deleted. **Reset entry** on a new skill restores its initial duplicate values and clears its private text; the new SID remains.

A stored use does not show whether a skill is active, inherited, suppressed or legal in a particular battle. Unopened files and scripts may contain additional references. Some auxiliary references are evidence only and cannot be edited directly from the usage list.

[Guide home](Home.md)
