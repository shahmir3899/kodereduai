# Question Parts, Phase 3: the phone editor (full parity with the web)

Status (2026-11-29): approved (all four answers as recommended) and built, uncommitted. Steps 1-6: shared
`partsDocument.js` generated + `.d.ts`, API/hooks, `PartsForm`, `PartsList`, `PartPickerSheet`, `PartSettingsSheet`,
`PartFields` (table cell sheet), `SaveDesignSheet`, `services/partsForm.ts`, picker groups, editor wiring, Structure
step. Type check clean; `partsForm.test.ts` + touched phone tests: 46 pass. Step 7 (Expo web on 8282 → scratch 8300,
SQLite): on paper 51 (made on the web) the phone showed both parts questions, added Part 2 to the MCQ with its
options and correct answer, typed a table cell through the cell sheet, and added a question from the web-saved school
design; all saved. Fixed on the way: the Build-your-own cards laid their text out side by side. Not checked in the
browser: worksheets (same editor), the rich-text editor for a part's text, rename/delete. Phone test list:
`docs/MOBILE_QA.md` section 6p.

## Goal
On the phone app, a teacher can do everything Phase 2 gave the web (user decision 5: full parity): build a
question from parts on a paper or a worksheet, see it on the preview, and use, save, rename and delete the school's
designs. Done when the Wave 1 test-set questions (`docs/paper-builder-v2-samples/parts-test-set/README.md`) can be
built in the phone app (checked in the Expo web build in the browser), and the phone test list is ready for the user.

## What stays the same
- No server change: the phone uses `paper-parts/` and `question-designs/` as the web does.
- No new native packages, so nothing changes in what the app needs from the phone. The work still reaches phones
  only with the next app build (the planned "one APK").
- The 20 existing types keep their current phone forms until Phase 4.

## How it looks on a phone
The phone editor today: the paper preview on top, the chosen question's form docked under it, pickers in bottom
sheets. Parts questions keep that shape:
1. **Add question** sheet: the same two new groups as the web, **Build your own** (Blank question; Start from a
   question type) and **School designs** (rename and delete for the teacher who saved one, or an admin).
2. **Docked form** for a parts question: heading, marks, the **parts list** (indented; each row has ↑ ↓, copy and
   delete), and **Add part**.
3. **Tapping a part** opens its **settings in a bottom sheet** (tall, scrolling), with the same editors as the web:
   numbered parts (one card per part), options with a "correct" tick, columns with "correct match" pickers, table,
   card sections, writing grid.
4. **Tables:** the grid scrolls sideways; **tapping a cell** opens a small sheet to type its text and its answer
   (boxes too small to type into well on a phone). Add / remove row and column buttons as on the web.
5. **Save this design for the school** opens a sheet with the name box.

## Files

### Shared with the web (generated)
| File | Change |
|---|---|
| `scripts/build-rich-editor.mjs` | `partsDocument.js` added to the shared list, so the phone gets the web's own helpers. |
| `mobile/services/shared/partsDocument.js` | Generated copy (do not edit). `blockDocument.js` is regenerated too (it gained the Structure-step and bank-picker changes in Phase 2). |
| `mobile/services/shared/partsDocument.d.ts` | Hand-written types for it, like `blockDocument.d.ts`. |

### New (phone)
| File | What it holds |
|---|---|
| `components/content/blocks/PartsForm.tsx` | The docked form for a parts question: heading, marks, parts list, Add part, Save design. |
| `components/content/blocks/PartsList.tsx` | The indented parts list with ↑ ↓, copy, delete. |
| `components/content/blocks/PartPickerSheet.tsx` | "Add part", grouped, with hints; layout parts disabled past three deep. |
| `components/content/blocks/PartSettingsSheet.tsx` | A part's settings (plain fields through the existing `FieldInput`). |
| `components/content/blocks/PartFields.tsx` | Numbered parts, options, columns, table (+ cell sheet), card sections, writing grid. |
| `components/content/blocks/SaveDesignSheet.tsx` | Name and save a design; rename sheet for School designs. |

### Changed (phone)
| File | Change |
|---|---|
| `components/content/blocks/BlockPaperEditor.tsx` | Loads the part list and school designs; shows `PartsForm` for a parts question; item keys and bank-id merge after autosave; copy, still-to-fill and summaries through `partsDocument`. |
| `components/content/blocks/TypePickerSheet.tsx` | The two new groups. |
| `components/content/blocks/StructureEditor.tsx` | Parts rows named after their design; number of parts editable when the question starts with numbered parts; copied rows rebuilt from built-in designs (as the web). |
| `services/api.ts`, `services/blockPaper.ts` | `getPartKinds`, school-design calls and their query hooks. |

## Steps (each ends with its tests)
1. **Shared helpers**: add `partsDocument.js` to the generator, regenerate, write `partsDocument.d.ts`.
2. **API and hooks** for part kinds and school designs.
3. **Parts form shell**: docked form, parts list, Add part sheet, part settings sheet (plain fields).
4. **Special editors** (`PartFields.tsx`): numbered parts, options, columns, table with cell sheet, card, grid.
5. **Picker groups and saved designs**: Build your own, School designs, save / rename / delete sheets.
6. **Editor wiring**: keys and bank ids, copy, still to fill, summaries, Structure step.
7. **Browser check**: the Expo web build on the scratch servers (backend 8300 on SQLite, never Supabase), build the
   photo's three questions and other Wave 1 questions on a paper and a worksheet; screenshots to the user; then the
   phone test list added to `docs/MOBILE_QA.md` for the user's own device test.

## Tests
- Shared helpers: the generator's check (`node scripts/build-rich-editor.mjs --check`), and a phone test that the
  copy is identical to the web file.
- Phone (jest): `partsForm.test.ts` for the phone-only helpers (summaries, which sheet opens, cell editing, design
  rename), `paperContract.test.ts` extended with `docs/paper-contract/parts-fixtures.json` and `parts-kinds.json`
  (every fixture question makes a valid list of parts rows on the phone), and the existing `blockPaper.test.ts` and
  `paperBuilder.test.ts` re-run.
- Only new and touched test files while building.

## Done when
- Every Wave 1 test-set question can be built in the phone app (browser check) and prints the same as on the web.
- Saved designs made on the web appear on the phone and the other way round.
- Existing phone forms, the Structure step and the bank picker work as before.
- The phone test list is written for the user.

## Not in Phase 3 (and why)
- **Tap-to-place pointers (Label the picture) and the crossword grid** belong to parts that arrive in Wave 2 and
  Wave 3. They are built on the web and the phone together in Phases 5 and 6, so parity holds.

## Questions for the user
1. **A part's settings open in a bottom sheet** when its row is tapped (the docked form stays short), rather than
   opening inline under the list. Agree?
2. **Reordering with ↑ ↓ buttons** on the phone, no drag. Agree?
3. **Table cells are edited by tapping them** (a small sheet with the cell's text and answer), not typed into tiny
   boxes in the grid. Agree?
4. **Pointers and crosswords** come with their parts in Phases 5 and 6, on web and phone together. Agree?
