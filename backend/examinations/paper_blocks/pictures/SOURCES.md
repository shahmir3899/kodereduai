# Picture library sources

- 523 pictures come from [Openclipart](https://openclipart.org), released under
  CC0 1.0 (public domain). No credit is required. Each one's Openclipart id is in
  `catalog.json` (`"source": "openclipart", "source_id": <id>`), so the original can be
  found at `https://openclipart.org/detail/<id>`.
- 15 pictures (apple, butterfly, cloud, door, fish, flower, party_hat, pencil, sign, star,
  window and the basic shapes) were drawn for this app and have no `source`.
- 10 more were drawn for the app on 2026-12-02 (Question Parts Phase 5, batch 5c): mercury, venus,
  mars, uranus, neptune, seed_parts, plant_cell, animal_cell, monitor and keyboard. The Openclipart
  versions were photos on black, or did not draw correctly in the Word copy, or none clean existed.

How the Openclipart pictures were prepared (2026-11-15):
- Chosen by name from line-art searches, then checked by eye one by one.
- Each SVG was cleaned before it was added: only plain drawing elements are kept. Scripts,
  embedded images, outside links, `<style>` blocks, filters and editor data were removed.
- Trimmed to the drawing, and numbers shortened, to keep the files small.
- An SVG is kept only when it is 40 KB or less; larger drawings are stored as PNG only.
  Every picture has a PNG, which the Word export uses.

Added 2026-12-02 (Question Parts Phase 5, batch 5c, the list the user approved): body_outline 14574,
plant_parts 321623, jupiter 337194, digestive_system 326993, pakistan_map 195755, computer_mouse 311199,
system_unit 275114, usb_stick 325011, cds 332597, printer 171421, speaker 226615, computer_set 296351.
`saturn` is a copy of `planet` (the same Openclipart 313012) under its own name. Cleaned the same way,
with `<style>` class rules copied onto the shapes first and hidden shapes dropped. digestive_system, cds
and computer_set are PNG only (over 40 KB). The monitor (324859), keyboard (347695) and animal cell
(66733) on the list were dropped for the drawn ones above: they printed as a black block, broken keys
and an empty outline.

To add a picture: put `<name>.svg` (or `<name>.png`) here, add a `catalog.json` entry with
`en`, `ur` and `tags`, and run `python scripts/paper_pictures_to_png.py` for the PNG copy.
The picture tests check that every catalog entry has its file and that SVGs stay clean.
