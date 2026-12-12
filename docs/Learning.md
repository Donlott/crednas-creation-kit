# Learning tables

Choose **Learning tables** to inspect and edit supported learn lists. Select a list, then select an entry and edit its requirements, linked content and other stored values. Reference pickers and translations help identify skills and related entries.

## Proficiency and rank

Choose a **Proficiency** and **Rank** from the dropdowns. **Level** is the separate unit level. For example, Dietrich learns Narrow Defense at Armor D. A dash with **No rank** means both codes are zero, as on many level or quest rewards. The editor shows Sword for the underlying type 0, which matters when you assign a rank. Check the conditions as well, using one ID per line.

| Code | Proficiency | Rank at the same numeric code |
| --- | --- | --- |
| 0 | Sword | No rank |
| 1 | Spear | E |
| 2 | Axe | E+ |
| 3 | Bow | D |
| 4 | Gauntlet | D+ |
| 5 | Black Magic | C |
| 6 | White Magic | C+ |
| 7 | Special | B |
| 8 | Infantry | B+ |
| 9 | Riding | A |
| 10 | Armor | A+ |
| 11 | Flying | S |
| 12 | Authority | S+ |

Special is the reserved proficiency slot in the aptitude layout. No original learning entries use it. Both dropdowns also accept numeric codes and preserve unknown values. Projects and exports still use the original numbers.

## Expand a list

Use **Add entry**, **Duplicate entry** or **Undo last addition** inside a supported list. Additions are appended while original entry order and identities are preserved. A duplicated entry copies its current editable values; it is not a shared edit of the original.

## Create a list

**New list** creates an empty list with a unique identifier. **Duplicate list** copies the selected list and its supported entries. New lists appear in the character learning chooser, but you must assign them to the intended records yourself.

**Remove new list** applies to newly created lists and checks supported incoming references. Deleting existing original lists is not supported. The editor does not determine whether the game accepts every possible list size, requirement combination or new identifier.

Learning lists and automatic [GLID progression](GLID.md) serve different purposes. Inspect the character's relevant links before assuming a learn-list change affects automatic progression.

[Guide home](Home.md)
