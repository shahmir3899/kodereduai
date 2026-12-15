# Exams and tests kept apart: plan

Status: **approved and built 2026-12-15, not committed.** The live database migration still needs its own approval.

## Goal

Each exam type says whether it is an **Exam** or a **Test**. Every exam of that type, old or new, follows it.

- The **type** decides exam or test.
- The **classes** are only who takes it. An exam starts with all classes ticked, a test with none. Nothing is blocked:
  an exam can be for one class, and a test for every class.

## What happens today

The system has no such setting, so each place guesses in its own way.

| Place | How it guesses | What goes wrong |
|---|---|---|
| Exams page tabs | In an exam group = exam, otherwise test | A one-class exam sits under Tests; a test for several classes sits under Exams |
| Exam off days | Words in the type's name ("test", "quiz", "monthly", "weekly", "assessment") | A test type with another name closes attendance between papers by default |
| Marks Entry, Results, Report Cards | No guess | Exams and tests are in one long list |
| Report card with no exam picked | Newest of any kind | A small quiz can become the main exam |
| Promotion advice, session health | Counts everything | Tests weigh like exams |
| Create Exam | One exam of a type per class and term | Fits exams, but would refuse a second monthly test in the same term |
| Create Test | One class only | Tests for several classes get made as exams |

Live data on 2026-12-15 (read only): no exam type is used both in a group and alone, so one choice per type fits every
school. School 1: three term types and "Monthly Tests". School 2: "Term Exam" and "Test", the second made as groups.

## Database (needs its own approval)

One new column on `ExamType`: `is_test`, yes/no, default no, with a database default because the migration reaches
the live database before the new code.

The same migration sets it to yes for existing types whose name matches the words the off-day rule already uses. So
"Monthly Tests" and "Test" are right from the first day, and no school's off-day default changes. Before it is applied
I list every type it would mark, for you to check. Any school can change the choice later. No exam or mark is touched.

## Server

1. `is_test` on the exam type (read and write), and read-only on exams and exam groups.
2. A type cannot be both "Final exam" and "Test": refused with a clear message.
3. `?kind=exam` or `?kind=test` on the exams and exam groups lists. Without it nothing changes, so older apps keep
   working.
4. Off days: the default comes from `is_test`, not from the name. Exam groups that exist keep their own setting.
5. Automatic choices prefer exams; a class that has only tests uses those, as today:
   - report card with no exam picked: the newest exam;
   - report card with exams and tests picked by hand: tests come first, and the newest **exam** is the main one;
   - promotion advice and the session health pass rate: exams only.
6. Create Exam's "one of this type per class and term" check stays for exams. For tests it compares the **name** too, so
   "Monthly Test April" can follow "Monthly Test March" but the same test cannot be made twice.
7. The usage warnings gain one: "14 exams use this type. They will move to the Tests tab."

Tests: the migration's word rule, exam and test refused together, `kind` on both lists, off-day default, report card
main exam (automatic, mixed by hand, tests only), promotion advice, a second test of one type in a term, other schools' data.

## 1. Web app

- **Exam Types:** an Exam / Test choice in the form (a type added inside Create Exam or Create Test gets that kind) and a "Test" badge on the card. Choosing Test turns off "Final exam".
- **Exams page:** each tab shows its groups, then its single-class ones, by `is_test`. The tab counts follow.
- **Create Exam:** only Exam types. All classes start ticked, except those with no subjects. If some classes already
  have this exam, the existing conflict message names them.
- **Create Test:** first asks "One class" (today's form) or "Several classes" (the Create Exam steps with Test types
  only and no class ticked).
- **Marks Entry, Results:** the type and exam lists have "Exams" and "Tests" headings. No headings when only one kind
  is there.
- **Report Cards:** the exam picker has the same headings, and starts on the newest exam.
- **Dashboards:** the "upcoming" exam count leaves tests out.
- **Results page fix:** it loads only the first 20 exams today; it will load all of them.

## 2. Mobile view

Same pages. Check at 375 px: the Exam / Test choice, the two tabs with mixed content, the "One class / Several classes"
question, and the list headings in the phone's own pickers.

## 3. Mobile app

- Exam Types: the choice, the pill and the new warning.
- Exams and Tests tabs follow `is_test`, groups first. "All class exams" stays as it is.
- Exam wizard: only Exam types, all classes ticked, and Select all / Clear. "Several classes" from the Tests tab opens
  the same wizard for tests.
- Marks Entry, Results, Report Cards: headings in the pickers, same starting exam as the web.
- Admin dashboard: the "upcoming" count leaves tests out.

The app needs the new server first: an older server ignores `kind`, and both tabs would show everything.

## 4. Docs

`API_ENDPOINTS.md`, `API_RESPONSES.md`, `BACKEND_APPS.md`, `FRONTEND_PAGES.md`, `MOBILE.md`.

## 5. User guide

Steps "Create Exam Types" and "Create an Exam": the new choice, and all classes ticked at the start. One new step on
creating a test. Videos: the web and phone clips of these two steps will look a little different; add them to the next
re-record batch in `GUIDE_VIDEO_REFRESH_PLAN.md`, not part of this work.

## 6. Landing site

Not needed: it does not describe exam types or tests separately.

## Order of work

| Batch | What | Result on its own |
|---|---|---|
| A | Column, server rules, Exam Types choice (web and phone) | Types are marked; automatic choices are right |
| B | Tabs, list headings, dashboards, Results fix (web and phone) | Exams and tests are seen apart |
| C | All classes ticked for exams, tests for several classes (web and phone) | Creating follows the same rule |

Docs and guide text go with each batch. Browser check on the scratch servers after each. Release: migration on the live
database, then backend, then web and one new APK. It can carry the uncommitted exam type usage work.

## Left out on purpose

- **A kind on each exam.** The type is enough; two settings could disagree.
- **Different class rules on the server.** Who takes it stays free.
- **Parent and student screens.** They keep one list by date; a "Test" label can be added later.
- **Teacher performance and study helper averages.** Unchanged; tests are part of how a student is doing.

## Decisions (user, 2026-12-15)

1. Existing types are filled in from their names.
2. Report cards leave tests out by default; they can be added by hand. When both are on a card, the newest exam is the
   main one.
3. Promotion advice skips tests.
