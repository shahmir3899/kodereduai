# Mobile app QA script

Manual checks to run on a real Android phone before each release build. The automated side is `npx jest` (nav rules per role and per module are in `mobile/__tests__/navConfig.test.ts` and `navMatrix.test.ts`); this script covers what only a device can show.

Accounts: use the dev test accounts listed in `CLAUDE.md` (Test Accounts), on School 37 (test school) and Demo School 42. Do not use real families or real data. The dev database is the remote Supabase one, so only use the test schools and note any write you make. Driver and Student/Parent accounts need to exist for these schools; create them through the web admin first if they do not.

Record every failure in `docs/PHASE5_KNOWN_FAILURES.md` with role, screen, steps and what you saw.

## 1. Every role: sign in and land

For each role (School Admin, Teacher, Manager, Driver, Student, Parent; Finance manager, Staff and Principal once Phase 7 is final):

1. Sign in. You land on that role's home tab, and the tabs match the role (no tab or More entry for something the web hides from that role).
2. Open **More**. Every entry opens a screen or an "Open on web" page; none is a dead end. Entries marked "Soon" are expected only for unbuilt screens.
3. Turn one module off for the school (web admin, school settings), pull to refresh or sign in again: its entries disappear from More. Turn it back on.
4. School switcher (users with more than one school): switch, the data changes, no screen shows the previous school's data.
5. Sign out, sign in as a different role on the same phone: nothing from the first user is visible.

## 2. Role checks

| Role | Must work | Must NOT be reachable |
|---|---|---|
| School Admin | Dashboard numbers, Manual Entry attendance, Students list and profile, Fee collection, Leave approvals, Staff directory (scroll past 20 staff), Messages, Face attendance entry | none (but Setup wizard, promotion, exam types/grade scale show "Open on web") |
| Teacher | Own classes only, Manual Entry, Marks Entry, Assessments, Results, Report cards, Assignments with submissions, Collect Payments, My Leave | Finance beyond Collect Payments, Staff directory, Face attendance, Hostel, Admissions |
| Manager | Timetable, Subjects, Calendar, content lists, Classes, Messages, My Leave | Students, Attendance entry, Finance, Transport, Library, Inventory |
| Driver | Home, Journey, Messages, My Leave, My Payslips | Anything academic or financial |
| Student | Dashboard, Schedule, Tasks (submit text + link), Results, Fees (view) | Other students' data |
| Parent | Children, per-child attendance/fees/results/timetable, Messages to teachers, Leave requests, Track bus | Another family's children |

Spot-check the boundary: sign in as Teacher and try to open a Student of another class by id from a notification or search; it must say not available.

## 3. Offline and session

1. Open Students, Subjects and Timetable while online, then turn on airplane mode: subjects and timetable still show (saved lists); the offline pill appears at the top.
2. Still offline, open Fees, Attendance, Marks: they show "No connection" with Try again, not an empty list.
3. Offline, try to save attendance, marks, a message, a leave request: each says nothing was saved because there is no connection; the form keeps what you typed.
4. Turn the connection back on: the pill goes away; Try again works.
5. Start the app offline while signed in: it must not clear your sign-in (it shows the login screen; signing in again works, and reconnecting then reopening keeps you in).
6. Session expiry: on the web, change this user's password (or wait for the refresh token to expire). Back in the app, any action returns to Login with "Your session has expired. Please sign in again."
7. A wrong password on Login says invalid credentials; with airplane mode on it says it cannot reach the server.

## 4. Push notifications

1. Sign in on the phone, allow notifications. Send a test notification from the web admin to this user: it arrives.
2. Sign out, then send another: it must NOT arrive on the phone (token unregistered on sign out).
3. Sign in as a different user, send to that user: it arrives for the new user only.
4. Tap a notification: the app opens (deep links are not wired yet, see PHASE5_KNOWN_FAILURES).

## 5. Accessibility

1. Turn on TalkBack. On Login, Home, a list screen and a form screen, swipe through: every control is announced with a name and role ("Save, button"); pickers say their current value; icons are not read as noise.
2. Open a picker (Select): TalkBack stays inside the sheet until it closes.
3. Set Android font size to the largest and Display size to largest. Check Login, Dashboard, Manual Entry attendance, Marks Entry and More: text may be large but nothing is cut off or overlapping, and every button is still tappable. (Text scaling is capped at 1.6x.)
4. In bright sunlight or with brightness low: status pills (Present, Absent, Pending) are readable.
5. Tap targets: you can hit every button with a thumb without mis-taps in the attendance and marks lists.

## 6. Driver and bus tracking

Follow the 12-step checklist in `docs/ANDROID_BACKGROUND_LOCATION.md`.

## 6b. Batch 10 phone checks

1. Driver: start a journey, move or walk about 100 m, confirm the parent app sees the bus (`route-journey/*`), end the journey. (The legacy student journey calls are gone.)
2. Driver: start a journey, force-close the app, reopen: the journey resumes. Pings keep arriving.
3. New phone: "Find your school" shows only the code box and the QR button. A real code (demo) continues to sign-in with the school name and logo; a wrong code says no school has it.
4. Scan a school QR code from School profile on another phone: it selects the school.
5. An old install that still had a student journey saved: the first ping gets a 404 and tracking stops without a crash.

## 6c. Batch 11 phone checks (teacher)

1. Teacher: More, Messages. Send a message to a parent of a class you teach; it appears in the thread. Try a parent of a class you do not teach: it is not offered.
2. Teacher: Report Cards, pick a class and exam, tap the class ZIP button, share the file from the share sheet.
3. Teacher with an inventory item assigned: More shows Inventory, and it lists the item. A teacher with none does not see it.
4. Sign out as one user and sign in as a different one on the same phone: the app shows the second user, not the first (seen once in the browser build).

## 6d. Batch 12 phone checks (teacher)

1. Teacher: More, Curriculum Coverage. Pick a class and subject; the topics list. Tap Planned date on one topic: the phone date picker opens, the date saves and shows; Clear planned date puts it back.
2. Teacher: Assignments, Daily diary (button under New assignment; check it is not hidden behind the keyboard or the tab bar on a small phone). Pick a class and today, write one subject, Save: it returns to the list and shows a Draft diary entry.
3. Teacher: a Class teacher badge (green) shows on the assignments of your own class; a subject you only teach shows Subject teacher (amber).
4. Teacher dashboard: Lesson plans this week shows the right done, published and draft counts for a week that has plans; Notifications shows the latest five.

## 6e. Batch 13 phone checks (student)
- [ ] Student Home: the nine quick links wrap cleanly on a small phone and every one opens its screen.
- [ ] Student Home on a school day: attendance tile shows a percentage; on a Sunday or holiday it shows N/A.
- [ ] Attendance: closed days are shaded and the Off day legend swatch is readable (light and dark).
- [ ] Results: expand an exam; a failed or absent subject shows the Fail or Absent pill (needs such a mark in a test school).

## 6f. Batch 14 phone checks (student)
- [ ] AI Study Helper: Clear chat asks first, then empties the chat; the six starter questions wrap cleanly and disappear after the first message.
- [ ] Fees: with more than one year of fees the year chips scroll sideways and the tiles change with the chosen year.
- [ ] Schedule: in a school with Break, Lunch or Assembly slots those rows show between the lessons, only on the days they apply to.

## 6g. Batch 15 phone checks (parent)
- [ ] Parent Home: the attention chips wrap on a small phone and each opens the right page (child attendance, fees, exam schedule, Leave, Messages).
- [ ] Messages: an open conversation shows the messages the right way up (it drew upside down in the browser preview), newest at the bottom.
- [ ] Leave: Withdraw asks first, then the request shows Cancelled.

## 6h. Batch 16 phone checks (finance)
- [ ] Finance manager Home: Account Balance tile and the Account balances list show the real balances; the Income vs expense panel sits under the quick links.
- [ ] Finance manager Fees: the fee collection card steps back through months and the list below still works.
- [ ] Finance manager Accounts: PDF and Excel buttons open the share sheet and the file opens.

## 6i. Batch 17 phone checks (finance)
- [ ] Accounts: the Ledger button opens the ledger; From and To date pickers work; rows read well with long descriptions.
- [ ] Expenses: the Expenses and Transfers tabs sit above the list; By month steps back and the list and the Category breakdown follow it.
- [ ] Transfers (read only): rows do not open an edit sheet; with a real transfer the from, to, amount and date show.

## 6j. Batch 18 phone checks (manager)
- [ ] Manager Home: the seven quick actions wrap cleanly and each opens its screen; the Lesson Plans tile shows a count and does nothing when tapped.
- [ ] Manager Exams: no buttons anywhere; tapping an exam expands its subjects with date, marks and pass mark.

## 6k. Batch 19 phone checks (manager)
- [ ] Manager Assignments: New assignment and Daily diary are there; published assignments show no actions; a draft shows Edit and Delete.
- [ ] Manager form: no Teacher or Status field; after Create the draft shows in the list; a teacher account then sees the draft and can publish it.
- [ ] Manager with a subject that has no teacher assigned: the message "No teacher is assigned to this subject..." shows and nothing is saved.

## 6l. Batch 20 phone checks (staff)
- [ ] Staff Home: Attendance this month shows present over working days; Leave balance shows days left; the Leave balance and Assigned items panels list real rows; the quick actions (My Profile, Apply Leave, Payslips, Notifications, Messages) wrap cleanly.
- [ ] My Attendance (every role that has it): the cards show the real counts and rate for the month (they showed 0 before the fix).

## 6m. Batch 21 phone checks (driver)
- [ ] Driver Home: the three tiles and four quick actions sit above the journey card and wrap cleanly; Start journey still works from there.
- [ ] More > My HR > My Payslips opens (empty until a payslip exists).
- [ ] Test login for browser or phone checks: `SEED_TEST_driver_app` in school 37 (a seed driver with vehicle `SEED-DRV-01` and a three-stop route; recreate with `python manage.py seed_test_driver`, delete with `--remove`).

## 6n. API cleanup phone checks (2026-11-02)
- [ ] Report card (admin, principal or teacher): pick a class, student and exam, choose Enhanced, tap Share report card PDF: the share sheet opens with a PDF that matches the card on screen (school name and logo, marks table, attendance, remarks, signatures). Repeat with Traditional (frame, gold labels). A student with an Urdu name prints the name.
- [ ] Class ZIP: All report cards for a small class: progress counts up, the ZIP opens in the share sheet, each PDF opens, and a student with no marks is listed as skipped.
- [ ] A long multi-exam card: it runs to a second page without cutting a table row.
- [ ] Driver: no Boarding tab; Home, Journey, Messages and More still work.

## 6o. Teacher performance report (2026-11-17)
- [ ] Teacher Home: the "My performance" card shows this month's score, band, own position ("5th of 22", or none if the school hides it) and up to three quickest wins; the (i) button opens a sheet with the school's own rules (cut-off time, deadlines, weights) and the wins; Details opens My Performance.
- [ ] More > My HR > My Performance: the month arrows move back and stop at this month; bars, "items to fix" lists and the "For information, not scored" panel show; a past frozen month says "Frozen on …".
- [ ] A teacher who is not teaching staff (or a manager): no card on Home, no My Performance in More.
- [ ] Admin or principal: More > HR & Staff > Teacher Performance lists teachers by rank with score and band; tapping one opens the breakdown; the (i) sheet opens; Share PDF and Share Excel open the share sheet and both files open on the phone.
- [ ] Read the info sheet and long lists with the font size turned up: nothing is cut off and the sheet scrolls.

## 6p. Questions made of parts (2026-11-29, docs/QUESTION_PARTS_PHASE3.md)

- [ ] Paper Builder > Fill > + Add question: "Build your own" and "School designs" sit above the question types; the cards are readable with the font size turned up.
- [ ] "Start from a question type" > Multiple choice > Use this type: the question opens with its parts list (Numbered parts → Picture, Text, Options).
- [ ] Tap "Numbered parts": the sheet scrolls; fill a part's text (the rich editor opens) and its options; the "correct" switch sticks after closing and reopening the sheet.
- [ ] Tap "Options" in the list: change "Look" to "A row of boxes"; the preview shows the options in boxes.
- [ ] Blank question > Add part > Table: tap a cell, type a number, Done; the grid shows it; Add row / Add column / Remove last row work; an empty cell takes an answer.
- [ ] ↑ ↓, copy and delete in the parts list move, copy and remove the right part; nothing else changes.
- [ ] "Save this design for the school", name it, Save: it appears under School designs, on the phone and on the website; Rename and Delete work only for its saver (or an admin).
- [ ] Use a school design: the new question has the design's parts and size, nothing filled in.
- [ ] Structure step: a parts question shows as "Multiple choice (parts)" (or "Own design (parts)"); changing its parts number adds empty parts; Apply keeps the question.
- [ ] Print, Word and Answer key for a paper with parts questions: they open, and the key lists the correct options and table answers.
- [ ] The same on a worksheet.

## 6q. New parts, batch 5a (2026-11-30, docs/QUESTION_PARTS_PHASE5.md)

- [ ] + Add question: "More designs" lists 11 designs (Fill in from a word bank, Read and answer, Join the letters...); each one adds a question with its heading filled in.
- [ ] "Sort into groups": type two headings, add three items, choose each item's group; close and reopen the sheet: the groups stay.
- [ ] "Circle, tick or colour": add items, turn on "right" for two; set "The child should" to Tick; the preview shows a box under each item.
- [ ] "Put in order": choose each item's right place; ↑ ↓ moves an item and its place goes with it; remove an item and the places close up.
- [ ] An item's picture: Choose, pick a library picture; the preview shows it.
- [ ] "Join the letters" on an Urdu paper: letters in boxes run right to left with + between and the answer line on the left.
- [ ] Print, Word and Answer key with these questions: the key lists the right items, the order and each group's items.

## 6r. New parts, batch 5b (2026-11-30)

- [ ] "Label the picture": choose a picture, tap it to add pointers; tap a dot, then tap the picture to move it; "Done moving"; type labels; the preview shows lines to numbered boxes in the same places.
- [ ] "Column sums": type numbers in one sum; the sheet shows "Worked out: …"; the answer key shows it; type another answer and the key shows yours.
- [ ] "Long division", "Trace" (try an Urdu word: dotted letters right to left, first one solid), "Numbers along a path" (circles wind back and forth between two pictures).
- [ ] "Name the pictures": pictures in speech bubbles with the tail where chosen; a frame set to "Wavy" prints a wavy edge.
- [ ] Word export of these: drawings come in as pictures, trace letters dotted.

## 6s. Wave 3 parts (2026-12-02, docs/QUESTION_PARTS_PHASE6.md)

- [ ] + Add question → "More designs" now also lists Venn diagram, Flow or cycle, Timeline, Mind map, Number bonds, Bar model, Read the graph, Draw the graph, Pictograph, Word search, Crossword, Cut and paste.
- [ ] Venn diagram: type two circle names, add items ("+ Add item"), choose where each belongs; tick "Print it in its place" on one; the preview shows it inside the circles and the others in the box above.
- [ ] Flow or cycle: set Look to "In a circle", tick "Leave empty for the child" on one box; the preview shows it empty with a small number; the answer key fills it in.
- [ ] Timeline and Mind map on an Urdu paper: the timeline runs right to left; the mind map's Urdu words sit inside their boxes.
- [ ] Number bond: whole 10, parts blank and 6, empty circle "Part 1"; the answer key says 4. Bar model with a "?" piece: the key works it out.
- [ ] Graph: add rows (name, value); tick "Left for the child to draw" on one; that bar is missing in the preview and listed in the key. Switch to Pictograph, choose a picture: rows show pictures and the key "= 2".
- [ ] Picture → Create: Angle (with protractor) and Coins and notes (type 100, 50, 10, 5) draw.
- [ ] Word search and Crossword: type words (and clues); the preview shows the grid; type a word that cannot cross (e.g. XYZ) and the preview names it; Shuffle changes the grid. Try an Urdu word search.
- [ ] Cut and paste: the preview shows numbered paste boxes and a dashed strip with the pieces mixed up.
- [ ] Maze and Dot to dot (Picture → Create, size "Full width"): both readable on the printed page.
- [ ] Print, Word and Answer key with these questions: Word has the clues and word lists as text; the answer key shows the solved grids.

## 6t. Next build: everything since the 1 December app (written 2026-12-07)

The last app is `EducationAI_v1.0.0_main_87d30838_20261201-1236.apk`. Run this section on the new one, on School 37 only, plus all of **6s** (new question designs). 6p to 6r were already in the last app: run them only if you never did.

**Start here (5 minutes)**
- [ ] Install over the old app: you stay signed in, and a paper made before still opens.
- [ ] Make a paper with one multiple-choice question; Print, Word and Answer key all open.

**Photo to paper**
- [ ] Paper Builder > Fill > from a photo: scan a clear printed page. "Check what was read" names each question ("Multiple choice · 5 parts", "Table"), never "custom".
- [ ] Turn one question off, then Add: only the others arrive. Pictures are cut from your photo.
- [ ] **Most important:** note the question bank's count for that subject. Add the scan, change a heading, wait for "All changes saved", change it again, wait. The bank grew once, by the number of scanned questions, and not again.
- [ ] Two pages in one scan: a numbered question running over the page comes back as one.
- [ ] An Urdu page into an empty paper: the paper turns right to left and the words are right.
- [ ] A "label the picture" page: the pointers land on the drawing.
- [ ] A dark or handwritten photo: something sensible comes back, or a plain message; the app does not crash.
- [ ] The same on a worksheet.

**Question editing**
- [ ] Select the second of two short questions, turn on "Put next to the question before": they print side by side, each with its number and marks. The first question has no such switch.
- [ ] Numbered parts > "Print OR between the parts": OR prints between them (Urdu: یا).
- [ ] A fraction typed in a question: in the Word file it is a real fraction you can click into.
- [ ] TalkBack on, "Label the picture": the picture is read out as a button.

**Skill assessments** (changed 4 December)
- [ ] Five students show at a time, in roll-number order (1, 2, 10, not 1, 10, 2).
- [ ] "Save & Next" saves those five and moves on; go back: the marks are there. The last page says "Save".
- [ ] Search finds a student who is on another page.

**Student progress report** (new 4 December)
- [ ] Staff: a student > Report. Parent: a child > Report. Student: More > My Report. Each shows attendance, skills, lessons and remarks.
- [ ] Change the period: the figures change. A period with nothing saved says so.
- [ ] Download PDF opens the share sheet.
- [ ] A parent sees only their own children.

**Word paper** (new 7 December)
- [ ] Question Papers > Upload paper: the phone's file list opens and a .docx or PDF can be picked and read. A .doc gets a plain message. A Word file or English PDF reads in seconds, and a file with no questions in it gives a message and a "Read with AI" button (grey, with the reason, when the AI has no credit); "Read with AI" asks first, and if the AI fails the first reading comes back with a message.
- [ ] Pick class, subject and an exam, then Read the paper: after about a minute the questions show with number and marks, and a line says if they add up to the exam total.
- [ ] Switch to another app while it reads and come back: it finishes.
- [ ] Change one number, Save paper: the builder opens on that paper. Upload a second one: the builder shows the second, not the first.

**Marks by question** (new 7 December; use the exam linked above, its questions must add up to its total)
- [ ] Marks Entry opens on By question. The keyboard's next key moves to the next question, then to the next student, and the keyboard never hides the box being typed in.
- [ ] A mark above the maximum turns red and Next refuses. Half a student's marks: their total stays as it was.
- [ ] Turn off the internet, type, Next: "No connection". Turn it on, Next: "Everything is saved". Reopen the subject: every mark is there.
- [ ] Total only: change the total of a student marked by question: it warns first. Then Absent, and back.

**Paper Builder fixes** (new 8 December)
- [ ] Count and write: type picture names. The empty first part is replaced, and the sheet can be set Ready.
- [ ] Name the pictures, and Circle, tick or colour: "Add pictures by name" fills the pictures.
- [ ] Number bonds and Column sums: choosing the row shows the boxes of every sum.
- [ ] Set a half-filled paper, then a worksheet, to Ready: a list says what is still to fill.
- [ ] New worksheet: opens on the questions; "Plan the structure first" works and marks may stay empty.
- [ ] A subject teacher who is not class teacher: Marks Entry lists the class and only its own section's students; another subject is not offered.

## 7. Performance feel

1. Students list with the largest class: scrolling is smooth, more rows load near the end.
2. Class picker with a large roster (Select with search): opens quickly and scrolls smoothly.
3. Cold start to home in under a few seconds on a mid-range phone; note the time.
4. Leave the app in the background for 10 minutes, return: it refreshes without a blank screen.

## 8. Release gate

All of sections 1 to 5 pass for every shipped role, section 6 passes for Driver, no open failure in `PHASE5_KNOWN_FAILURES.md` marked blocking.
