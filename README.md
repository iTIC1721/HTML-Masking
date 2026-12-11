<div align="center">

# HTML Masking

**Keep the layout of an HTML document, hide its content step by step**

English | [한국어](README.ko.md)

</div>

Use it when you need to show a report or dashboard in HTML to outsiders, or turn it into a sample: the layout stays, the content goes.
It is a single file (`mask_html.py`) and needs only the standard library of Python 3.10 or later.

| Original | Level 1 |
| :---: | :---: |
| ![Original](docs/images/en/sample_report.png) | ![Level 1](docs/images/en/level1.png) |
| **Level 2 (default)** | **Level 3** |
| ![Level 2](docs/images/en/level2.png) | ![Level 3](docs/images/en/level3.png) |

<sub>The sample and its outputs are in [`examples/en/`](examples/en) (a Korean sample is in [`examples/ko/`](examples/ko)). All names and contact details are fictional.</sub>

## At a glance

| Level | What changes | What stays | Use it for | Reversible |
| :---: | --- | --- | --- | :---: |
| **1** | Names (from a list), personal data (detected), dates, numbers | All other text | Handing a document to an outside AI or partner | Names and personal data |
| **2** | All text → natural-looking filler | Word lengths, spacing, punctuation, tag structure | Mockups, slides, bug reports | No |
| **3** | All text → random letters | Word lengths, spacing, punctuation, tag structure | When nothing may be readable | No |

Every level also handles link URLs, embedded images (grey placeholders of the same size), HTML comments (removed) and author metadata.

## Quick start

```bash
git clone https://github.com/iTIC1721/HTML-Masking.git
cd HTML-Masking

python mask_html.py report.html              # level 2 -> report_masked.html
python mask_html.py report.html --level 3    # level 3
python mask_html.py report.html --level 1 --people "Jane Doe,John Smith"   # level 1
```

To process a whole folder, use `python mask_html.py docs -r -o out --anon-names`.

## Levels

### Level 1

Keeps the text and replaces only the values that identify people and organizations with fake values of the same shape.

- **Names**: names listed with `--people` and `--orgs` become fake names of the same or similar length, and every part of a name (first name, last name) changes. For Korean names, the final consonant is matched so that the following particle (`이/가`, `을/를`) still fits. [Faker](https://faker.readthedocs.io/) is used when installed.
- **Personal data** (on by default): finds email addresses, card numbers and Korean phone, resident registration, business registration and driver's license numbers. Validation rules cut false positives, and fake numbers are built so that they cannot be real ones.
- **Dates and numbers** (on by default): shifts every date (`2026-12-10`, `March 3, 2027`, `3rd March 2027`, `12/10/2026`, Korean dates) by the same number of days, keeping weekdays, and turns each number into the same fake number wherever it appears. Country codes such as `+1` stay.
- **Restore**: save the mapping with `--mapping-out`, then turn names and personal data back with `--restore`.

```bash
python mask_html.py report.html --level 1 --people @people.txt --orgs @orgs.txt \
    --key my-secret --mapping-out map.json
python mask_html.py ai_answer.txt --restore map.json
```

> [!WARNING]
> Level 1 cannot find names that are not in the lists, and all other text stays as it is. If no name changes, the report shows a warning. The mapping file recovers the original values, so never share it.

<details>
<summary>Level 1 options</summary>

| Option | Description |
| --- | --- |
| `--people`, `--orgs` | Lists of person and organization names (comma-separated, `@file` to read from a file) |
| `--name-variants` | Also replace name parts: a Korean given name without the surname, Latin first and last names separately (off by default because they can clash with common words) |
| `--detect TYPES` | `email`, `phone`, `rrn`, `card`, `bizno`, `license`, `ip`. Default `all` (all but ip); `none` turns it off |
| `--no-shift-dates`, `--no-keep-weekday`, `--no-md-dates` | Turn off date shifting, weekday keeping, short dates (`12/10`) |
| `--date-shift-range LO:HI` | Range of the shift in days (default `-365:365`) |
| `--numbers keep\|consistent\|scale` | Keep numbers / same number → same fake number (default) / one common factor (keeps ratios, but one known number reveals it) |
| `--key` | With the same key, documents and runs get the same fake values (without one, a new secret per run) |
| `--mapping-out`, `--restore` | Save the mapping, turn fake values back into the originals |

</details>

### Level 2 (default)

Replaces the text with filler that looks natural at a glance and has nothing to do with the original.

- Latin text becomes Lorem ipsum words of the same length, keeping capitalization. Contraction and ordinal tails (`CEO's`, `isn't`, `3rd`) keep their shape, words longer than any Lorem word become one Latin-looking word, and month and weekday names become other month and weekday names.
- Korean text becomes Korean filler built from real sentence patterns: every word gets a role in its sentence (topic, object, modifier, connective, predicate), a sentence ends in a predicate (`~합니다`), a word before a comma is a connective (`~하며`), and a word after a digit is a counter (`개`, `명`).
- Text that is not prose, such as table cells and headings, becomes bare noun phrases. Nouns are picked at random from common business words unrelated to the original.
- Dates and times (`March 3, 2027`, `12/10/2026`, `14:30`, Korean dates) and years become valid values unrelated to the original.
- Words of two or more syllables and years from the original are never generated again, even by chance. Korean filler uses only syllables the document already uses, so embedded subset fonts do not break.
- `--style plain` ends Korean sentences in `~한다`, `--style polite` in `~해요`.

The Korean generator follows the approach of [Korem Ipsum](https://github.com/sei0/korem-ipsum) (MIT); the word lists are hand-written.

### Level 3

Replaces every letter with a random letter of the same script. Latin letters are swapped within width groups (narrow `i`, `l`; wide `m`, `w`) so that line breaks stay put. `--repeat` repeats one letter instead (`xxx`, `가가가`).

## Common options

| Option | Description |
| --- | --- |
| `--level 1\|2\|3` | Level (default 2) |
| `-o`, `-r`, `--anon-names` | Output path, include subfolders, name outputs like `masked_001.html` |
| `--keep "button,nav,.toc"` | Keep the text of these elements (menus, buttons, etc.) |
| `--keep-words "Summary,Details"` | Keep these words |
| `--check "Jane Doe,A-1234"` | Report how often each term remains; exit with code 1 if any does |
| `--images keep`, `--comments keep`, `--urls keep` | Keep embedded images, comments, link URLs |
| `--encoding shift_jis` | Force the input encoding (default: detect; output keeps the same encoding) |
| `--seed 123` | Reproduce the same output (default: random each run; the seed is never printed) |
| `--dry-run` | Print the report without saving |

Run `python mask_html.py --help` for the full list.

## What is not changed, and limits

- Tag structure, class, id and style attributes (bar widths, etc.), resource URLs (`src`, `<link href>`) and the content of `<script>` and `<style>` are not changed. The report warns how many letters remain there.
- To keep the layout, word lengths, digit counts and punctuation positions match the original. Someone who knows the original or its template can tell what kind of document it is.

<details>
<summary>Other limits</summary>

- Level 1 detection is built for Korean formats. US SSNs and phone numbers are not detected as personal data, though their digits still change as numbers.
- A numeric date such as `12/10/2026` is read month first unless other numeric dates in the document (`25/12/2026`) show day first.
- Level 2 writes Korean filler only for Hangul text; other text is replaced word by word with Lorem ipsum, so it does not read as sentences.
- Level 2 Latin filler has the same letter count but not the same letter widths, so line breaks can shift slightly in proportional fonts.
- Text inside images is not read (embedded images become grey placeholders).
- Dates shifted and numbers changed at level 1 are not in the mapping, so they are not restored.
- Scripts with separate vowel signs, such as Thai and Hindi, and decomposed Hangul (NFD) are not handled correctly.
- Shift_JIS, GB2312 and Big5 documents without a charset declaration need `--encoding`.
- It works at the tokenizer level, not as a full HTML parser. Elements kept with `--keep` need closing tags to be exact.

</details>

## License

[MIT](LICENSE)
