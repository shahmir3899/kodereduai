"""Question parts (docs/QUESTION_PARTS_PLAN.md, schema in docs/paper-contract/parts.md): a ``custom`` question is a
small tree of parts instead of one fixed type. This is the one list of part kinds; web and mobile read it from
``GET paper-parts/``, the server checks saved papers against it, and (Phase 7) the scan prompt is built from it.

Parts reuse the block registry's field checks (``registry._check_field``), so a part's fields are checked and
reported the same way as a block's.

A ``list`` part holds one ``template`` (the design of one numbered item) and ``items`` (the content of each).
Content fields (marked ``content``) go in the items; ``resolve_item`` puts them back into a copy of the template,
and everything else here (checks, rendering, answer key, question bank) works on those resolved parts.
"""
from copy import deepcopy
from typing import Any, Dict, Iterator, List, Optional, Tuple

PARTS_BLOCK = 'custom'
MAX_DEPTH = 3
MAX_PARTS = 200
MAX_LIST_ITEMS = 60
# Keys an item of a list may hold besides template part ids.
# ``key`` is the editors' own handle for an item, used to put bank ids back after an autosave.
ITEM_KEYS = {'marks', 'bloom_level', 'question_id', 'key'}

LAYOUT_KINDS = {'list', 'row', 'columns', 'table', 'card', 'frame'}
# Field kinds checked here; the rest go to registry._check_field.
OWN_KINDS = {'parts', 'items', 'columns', 'cells', 'sections', 'links', 'int_list', 'number_list', 'choice_list', 'cell_map'}


def _f(name, label, kind, **extra):
    return {'name': name, 'label': label, 'kind': kind, **extra}


def _c(name, label, kind, **extra):
    """A content field: filled per item in a list, kept out of saved designs."""
    return _f(name, label, kind, content=True, **extra)


SIZES = ['s', 'm', 'l']
SIZE_LABELS = {'s': 'Small', 'm': 'Medium', 'l': 'Large', 'xl': 'Extra large', 'full': 'Full width'}
PER_ROW = ['auto', 1, 2, 3, 4, 5, 6, 7, 8]
BOX = ['none', 'solid', 'dashed']
BOX_LABELS = {'none': 'No box', 'solid': 'Solid line', 'dashed': 'Dashed line'}
FRAME_STYLES = ['solid', 'dashed', 'rounded', 'none']
FRAME_LABELS = {'solid': 'Solid line', 'dashed': 'Dashed line', 'rounded': 'Rounded', 'none': 'No border'}
MAX_WORDS = 20
MAX_ENTRIES = 12
MAX_POINTERS = 16
MAX_LEGEND = 6
MAX_VENN = 15
MAX_STEPS = 8
MAX_EVENTS = 10
MAX_BRANCHES = 8
MAX_GRAPH_ROWS = 10
MAX_PUZZLE_WORDS = 15
# Venn regions: the circles an item is in ('12' = in circles 1 and 2 only), or outside them all.
VENN_REGIONS = ['1', '2', '3', '12', '13', '23', '123', 'out']
VENN_LABELS = {'1': 'Circle 1 only', '2': 'Circle 2 only', '3': 'Circle 3 only', '12': 'Circles 1 and 2',
               '13': 'Circles 1 and 3', '23': 'Circles 2 and 3', '123': 'All three circles', 'out': 'Outside the circles'}
# An item to mark, order or sort: a word or number, a picture, or both.
ENTRY_FIELDS = [_f('text', 'Text', 'text', max_length=120, optional=True), _f('picture', 'Picture', 'picture', optional=True)]

COMMON_FIELDS = [
    _f('align', 'Line up', 'choice', choices=['start', 'center', 'end'], optional=True,
       labels={'start': 'Start', 'center': 'Middle', 'end': 'End'}),
    _f('width', 'Width (%)', 'int', min=10, max=100, optional=True),
    # A part a teacher may leave empty (an MCQ's picture): nothing prints and nothing is "still to fill".
    _f('optional', 'May be left empty', 'bool', optional=True),
]

PART_KINDS: Dict[str, Dict[str, Any]] = {
    # --- layout: parts that hold other parts ---
    'list': {'label': 'Numbered parts', 'group': 'layout', 'hint': 'Parts (i), (ii), (iii) that share one design.',
             'fields': [
                 _f('numbering', 'Number the parts', 'choice', choices=['roman', 'number', 'letter', 'none'],
                    default='roman', optional=True,
                    labels={'roman': 'i, ii, iii', 'number': '1, 2, 3', 'letter': 'a, b, c', 'none': 'No numbers'}),
                 _f('attempt', 'Attempt any', 'int', min=1, max=MAX_LIST_ITEMS, optional=True,
                    help='Leave empty when every part must be answered.'),
                 # Focus papers write "a. 18, 20 OR b. 22, 33" (Class 5 Maths), not "Attempt any 1" (2026-12-01).
                 _f('or_between', 'Print OR between the parts (answer one)', 'bool', default=False, optional=True,
                    help='The child answers one part. Use instead of "Attempt any".'),
                 _f('template', 'Design of one part', 'parts', min=1),
                 _c('items', 'Parts', 'items', max=MAX_LIST_ITEMS),
             ]},
    'row': {'label': 'Side by side', 'group': 'layout', 'hint': 'Parts next to each other, wrapping onto new lines.',
            'fields': [
                _f('children', 'Parts', 'parts'),
                _f('per_row', 'Per line', 'choice', choices=PER_ROW, default='auto', optional=True, labels={'auto': 'As they fit'}),
                _f('gap', 'Space between', 'choice', choices=SIZES, default='m', optional=True, labels=SIZE_LABELS),
                _f('spread', 'Place', 'choice', choices=['start', 'center', 'spread'], default='start', optional=True,
                   labels={'start': 'From the start', 'center': 'In the middle', 'spread': 'Spread out'}),
                _f('centre_last', 'Short last line in the middle', 'bool', default=False, optional=True),
                # A row of shapes along a winding line (TS07: numbers in circles from a child to a house).
                _f('arrange', 'Arrange shapes', 'choice', choices=['flow', 'path'], default='flow', optional=True,
                   labels={'flow': 'In lines', 'path': 'Along a winding path'},
                   help='"Along a winding path" works for a row of shapes only.'),
                _c('start_picture', 'Picture at the start of the path', 'picture', optional=True),
                _c('end_picture', 'Picture at the end of the path', 'picture', optional=True),
            ]},
    'columns': {'label': 'Columns to match', 'group': 'layout', 'hint': '2 or 3 columns lined up, to join or match.',
                'fields': [
                    _f('count', 'Columns', 'choice', choices=[2, 3], default=2),
                    _f('headings', 'Headings', 'text_list', max=3, optional=True),
                    _c('columns', 'Entries', 'columns'),
                    _f('box', 'Box around entries', 'choice_list', choices=BOX, max=3, optional=True, labels=BOX_LABELS),
                    _f('dots', 'Dots to join', 'bool', default=False, optional=True),
                    _f('keys', 'Number the entries', 'choice', choices=['none', 'number_letter'], default='none',
                       optional=True, labels={'none': 'No numbers', 'number_letter': '1, 2 and a, b'}),
                    _f('shuffle', 'Mix the last column when printing', 'bool', default=False, optional=True),
                    _c('answer', 'Correct matches', 'links', optional=True),
                ]},
    'table': {'label': 'Table', 'group': 'layout', 'hint': 'Rows and columns; an empty cell is a space to write in.',
              'fields': [
                  _f('rows', 'Rows', 'int', min=1, max=30, default=3),
                  _f('cols', 'Columns', 'int', min=1, max=12, default=2),
                  _f('widths', 'Column widths (%)', 'int_list', min_value=5, max_value=100, max=12, optional=True),
                  _f('border', 'Lines', 'choice', choices=['all', 'outer', 'none'], default='all', optional=True,
                     labels={'all': 'All lines', 'outer': 'Outside only', 'none': 'No lines'}),
                  _f('heading_row', 'First row is a heading', 'bool', default=False, optional=True),
                  _c('cells', 'Cells', 'cells'),
              ]},
    'card': {'label': 'Card', 'group': 'layout', 'hint': 'A framed box split into sections.',
             'fields': [
                 _f('sections', 'Sections', 'sections', min=1, max=3),
                 _f('border', 'Border', 'choice', choices=['solid', 'dashed'], default='solid', optional=True,
                    labels=BOX_LABELS),
             ]},
    'frame': {'label': 'Frame', 'group': 'layout', 'hint': 'A border around parts, or an empty box to draw in.',
              'fields': [
                  _f('children', 'Parts', 'parts', optional=True),
                  _f('style', 'Border', 'choice', choices=['solid', 'dashed', 'rounded', 'wavy', 'bubble', 'none'],
                     default='solid', optional=True,
                     labels={'solid': 'Solid line', 'dashed': 'Dashed line', 'rounded': 'Rounded', 'wavy': 'Wavy',
                             'bubble': 'Speech bubble', 'none': 'No border'}),
                  _f('tail', 'Bubble tail', 'choice', choices=['start', 'center', 'end'], default='start', optional=True,
                     labels={'start': 'At the start', 'center': 'In the middle', 'end': 'At the end'},
                     help='For a speech bubble.'),
                  _f('label', 'Label', 'text', max_length=80, optional=True),
                  _f('height', 'Height', 'int', min=20, max=800, optional=True),
              ]},
    # --- content: what is shown ---
    'text': {'label': 'Text', 'group': 'content', 'hint': 'Question or instruction text.',
             'fields': [
                 _c('text', 'Text', 'richtext'),
                 _f('style', 'Style', 'choice', choices=['normal', 'heading', 'small'], default='normal', optional=True,
                    labels={'normal': 'Normal', 'heading': 'Heading', 'small': 'Small'}),
             ]},
    'blanks': {'label': 'Text with blanks', 'group': 'content', 'hint': 'Type ___ where each blank goes.',
               'fields': [
                   _c('text', 'Text (type ___ for a blank)', 'richtext'),
                   _f('blank_style', 'Blank', 'choice', choices=['line', 'dotted', 'box'], default='line', optional=True,
                      labels={'line': 'Line', 'dotted': 'Dotted line', 'box': 'Box'}),
                   _c('answers', 'Answers', 'text_list', max=20, optional=True),
               ]},
    'shape_label': {'label': 'Label in a shape', 'group': 'content',
                    'hint': 'A number or letter in a cloud, circle, box or egg; empty for the child to write in.',
                    'fields': [
                        _f('shape', 'Shape', 'choice', choices=['cloud', 'circle', 'box', 'egg', 'star', 'train_car'],
                           default='cloud', labels={'cloud': 'Cloud', 'circle': 'Circle', 'box': 'Box', 'egg': 'Egg',
                                                    'star': 'Star', 'train_car': 'Train car'}),
                        _c('label', 'Label (empty = to write in)', 'text', max_length=8, optional=True),
                        _f('size', 'Size', 'choice', choices=SIZES, default='m', optional=True, labels=SIZE_LABELS),
                        _c('answer', 'Answer', 'text', max_length=8, optional=True),
                    ]},
    'outline': {'label': 'Big outline letter', 'group': 'content', 'hint': 'A hollow letter or number to colour.',
                'fields': [
                    _c('text', 'Letter or number', 'text', max_length=2),
                    _f('size', 'Size', 'choice', choices=['m', 'l', 'xl'], default='xl', optional=True, labels=SIZE_LABELS),
                ]},
    'letter_rows': {'label': 'Rows of letters', 'group': 'content', 'hint': 'Letters spread across rows, to circle.',
                    'fields': [_c('rows', 'Rows of letters', 'letter_rows', max=10)]},
    'picture': {'label': 'Picture', 'group': 'content', 'hint': 'From the library, your uploads, or made by the app.',
                'fields': [
                    _c('picture', 'Picture', 'picture'),
                    _f('size', 'Size', 'choice', choices=['s', 'm', 'l', 'xl', 'full'], default='m', optional=True,
                       labels=SIZE_LABELS),
                    _f('place', 'Place', 'choice', choices=['block', 'beside'], default='block', optional=True,
                       labels={'block': 'On its own line', 'beside': 'Beside the text'}),
                ]},
    'picture_repeat': {'label': 'Picture repeated', 'group': 'content', 'hint': 'The same picture several times, to count.',
                       'fields': [
                           _c('picture', 'Picture', 'picture'),
                           _c('count', 'How many', 'int', min=1, max=12, default=3),
                           _f('size', 'Size', 'choice', choices=['s', 'm'], default='s', optional=True, labels=SIZE_LABELS),
                       ]},
    'compare': {'label': 'Compare', 'group': 'content', 'hint': 'Big and small, or long and short.',
                'fields': [
                    _f('mode', 'Compare', 'choice', choices=['size', 'length'], default='size',
                       labels={'size': 'Big and small', 'length': 'Long and short'}),
                    _c('picture', 'Picture (for big and small)', 'picture', optional=True),
                    _f('scales', 'Sizes', 'number_list', min_value=0.05, max_value=1, max=4, optional=True),
                ]},
    'decoration': {'label': 'Decoration', 'group': 'content', 'hint': 'A train engine or stars.',
                   'fields': [_f('name', 'Decoration', 'choice', choices=['train_engine', 'stars'], default='stars',
                                 labels={'train_engine': 'Train engine', 'stars': 'Stars'})]},
    # --- answers: where the child writes or marks ---
    'writing': {'label': 'Writing space', 'group': 'answers', 'hint': 'Lines, copybook lines or a grid of boxes.',
                'fields': [
                    _f('style', 'Kind', 'choice', choices=['lines', 'dotted_lines', 'band', 'grid'], default='lines',
                       labels={'lines': 'Lines', 'dotted_lines': 'Dotted lines', 'band': 'Copybook lines', 'grid': 'Grid of boxes'}),
                    _f('lines', 'Lines', 'int', min=1, max=30, default=2, optional=True),
                    _f('rows', 'Rows', 'int', min=1, max=30, default=4, optional=True),
                    _f('cols', 'Boxes per row', 'int', min=1, max=30, default=5, optional=True),
                    _f('band', 'Copybook lines', 'choice', choices=['four', 'one'], default='four', optional=True,
                       labels={'four': 'Four lines', 'one': 'One line'}),
                    _f('colour', 'Colour', 'choice', choices=['colour', 'black'], default='colour', optional=True,
                       labels={'colour': 'Red and blue', 'black': 'Black'}),
                    _c('filled', 'Printed in the grid', 'cell_map', optional=True),
                    _c('answers', 'Grid answers', 'cell_map', optional=True),
                    _c('answer', 'Model answer', 'richtext', optional=True),
                ]},
    'answer_box': {'label': 'Answer box', 'group': 'answers', 'hint': 'A small box for a number, word or letter.',
                   'fields': [
                       _f('size', 'Size', 'choice', choices=SIZES, default='m', optional=True, labels=SIZE_LABELS),
                       _c('answer', 'Answer', 'text', max_length=200, optional=True),
                   ]},
    'answer_line': {'label': 'Answer line', 'group': 'answers', 'hint': 'One line to write on.',
                    'fields': [
                        _f('length', 'Length', 'choice', choices=['short', 'medium', 'full'], default='medium', optional=True,
                           labels={'short': 'Short', 'medium': 'Medium', 'full': 'Whole line'}),
                        _f('style', 'Line', 'choice', choices=['solid', 'dotted'], default='solid', optional=True,
                           labels={'solid': 'Solid', 'dotted': 'Dotted'}),
                        _c('answer', 'Answer', 'richtext', optional=True),
                    ]},
    'options': {'label': 'Options', 'group': 'answers', 'hint': 'Choices to circle, tick or fill in.',
                'fields': [
                    _c('options', 'Options', 'list', min=2, max=6, fields=[
                        _f('text', 'Option', 'richtext', optional=True), _f('picture', 'Picture', 'picture', optional=True),
                    ]),
                    _f('style', 'Look', 'choice', choices=['plain', 'boxed', 'tick', 'bubble', 'inline'], default='plain',
                       optional=True, labels={'plain': 'A. B. C.', 'boxed': 'A row of boxes', 'tick': 'Tick boxes',
                                              'bubble': 'Bubbles to fill', 'inline': 'After the sentence'}),
                    _f('keys', 'Letters', 'choice', choices=['letter', 'number', 'none'], default='letter', optional=True,
                       labels={'letter': 'A, B, C', 'number': '1, 2, 3', 'none': 'None'}),
                    _f('per_row', 'Per line', 'choice', choices=['auto', 1, 2, 3, 4], default='auto', optional=True,
                       labels={'auto': 'As they fit'}),
                    _c('answer', 'Correct option(s)', 'int_list', min_value=0, max_value=5, max=6, optional=True),
                ]},
    'true_false': {'label': 'True / False', 'group': 'answers', 'hint': '"True / False" printed to circle.',
                   'fields': [_c('answer', 'Answer', 'choice', choices=['TRUE', 'FALSE'], optional=True,
                                 labels={'TRUE': 'True', 'FALSE': 'False'})]},
    # --- Wave 2 (docs/QUESTION_PARTS_PHASE5.md, batch 5a) ---
    'passage': {'label': 'Passage', 'group': 'content',
                'hint': 'A paragraph, poem or case study that the questions after it are about.',
                'fields': [
                    _c('title', 'Title', 'text', max_length=120, optional=True),
                    _c('text', 'Passage', 'richtext'),
                    _c('picture', 'Picture beside it', 'picture', optional=True),
                    _f('line_numbers', 'Number the lines', 'bool', default=False, optional=True),
                    _f('style', 'Border', 'choice', choices=FRAME_STYLES, default='rounded', optional=True, labels=FRAME_LABELS),
                ]},
    'word_bank': {'label': 'Word bank', 'group': 'content', 'hint': 'A box of words to choose from.',
                  'fields': [
                      _c('title', 'Title', 'text', max_length=60, optional=True, help='Leave empty for "Word bank".'),
                      _c('words', 'Words', 'text_list', max=MAX_WORDS),
                      _f('style', 'Border', 'choice', choices=FRAME_STYLES, default='dashed', optional=True, labels=FRAME_LABELS),
                      _f('shuffle', 'Mix the words when printing', 'bool', default=False, optional=True),
                  ]},
    'tiles': {'label': 'Tiles', 'group': 'content',
              'hint': 'Jumbled words or letters in boxes; or Urdu letters to join into a word.',
              'fields': [
                  _c('tiles', 'Tiles', 'text_list', max=MAX_WORDS),
                  _f('style', 'Kind', 'choice', choices=['plain', 'join'], default='plain', optional=True,
                     labels={'plain': 'Boxes', 'join': 'Join into a word (letter + letter = ___)'}),
                  _f('shuffle', 'Mix the tiles when printing', 'bool', default=False, optional=True),
                  _c('answer', 'Answer', 'text', max_length=200, optional=True),
              ]},
    'mark_items': {'label': 'Items to mark', 'group': 'answers',
                   'hint': 'A row of words, numbers or pictures to circle, tick, colour or cross out.',
                   'fields': [
                       _c('entries', 'Items', 'list', max=MAX_ENTRIES, fields=ENTRY_FIELDS),
                       _f('action', 'The child should', 'choice', choices=['circle', 'tick', 'colour', 'cross'],
                          default='circle', optional=True,
                          labels={'circle': 'Circle', 'tick': 'Tick (boxes printed)', 'colour': 'Colour', 'cross': 'Cross out'}),
                       _f('per_row', 'Per line', 'choice', choices=PER_ROW, default='auto', optional=True, labels={'auto': 'As they fit'}),
                       _c('answer', 'Right items', 'int_list', min_value=0, max_value=MAX_ENTRIES - 1, max=MAX_ENTRIES, optional=True),
                   ]},
    'ordering': {'label': 'Put in order', 'group': 'answers',
                 'hint': 'Items with numbered boxes, to put in the right order.',
                 'fields': [
                     _c('entries', 'Items (as printed)', 'list', max=MAX_ENTRIES, fields=ENTRY_FIELDS),
                     _f('layout', 'Boxes', 'choice', choices=['beside', 'below'], default='beside', optional=True,
                        labels={'beside': 'A box beside each item', 'below': 'A row of boxes below the items'}),
                     _f('per_row', 'Per line', 'choice', choices=PER_ROW, default='auto', optional=True, labels={'auto': 'As they fit'}),
                     _c('answer', 'Right place of each item', 'int_list', min_value=1, max_value=MAX_ENTRIES, max=MAX_ENTRIES,
                        optional=True),
                 ]},
    'drawing': {'label': 'Drawing box', 'group': 'answers',
                'hint': 'An empty box to draw in, with a picture to add to if you like.',
                'fields': [
                    _c('label', 'Label in the box', 'text', max_length=80, optional=True),
                    _c('picture', 'Picture to add to', 'picture', optional=True),
                    _f('height', 'Height', 'choice', choices=['s', 'm', 'l'], default='m', optional=True,
                       labels={'s': 'Small (4 cm)', 'm': 'Medium (7 cm)', 'l': 'Large (11 cm)'}),
                    _f('style', 'Border', 'choice', choices=['solid', 'dashed', 'none'], default='solid', optional=True,
                       labels=FRAME_LABELS),
                ]},
    # --- Wave 2, batch 5b ---
    'trace': {'label': 'Trace', 'group': 'content', 'hint': 'Dotted letters, words or numbers to trace over (English or Urdu).',
              'fields': [
                  _c('text', 'Text to trace', 'text', max_length=40),
                  _f('size', 'Size', 'choice', choices=['s', 'm', 'l'], default='m', optional=True, labels=SIZE_LABELS),
                  _f('repeats', 'How many times', 'int', min=1, max=8, default=3, optional=True),
                  _f('guide', 'Lines', 'choice', choices=['four', 'one', 'none'], default='four', optional=True,
                     labels={'four': 'Copybook lines', 'one': 'One line', 'none': 'No lines'}),
                  _f('model_first', 'First one printed solid, as an example', 'bool', default=True, optional=True),
              ]},
    'label_picture': {'label': 'Label the picture', 'group': 'diagrams',
                      'hint': 'A picture with lines from places on it to empty boxes to write the names in.',
                      'fields': [
                          _c('picture', 'Picture', 'picture'),
                          _c('pointers', 'Pointers', 'list', max=MAX_POINTERS, fields=[
                              _f('x', 'Across (%)', 'int', min=0, max=100),
                              _f('y', 'Down (%)', 'int', min=0, max=100),
                              _f('side', 'Box on the', 'choice', choices=['left', 'right'], labels={'left': 'Left', 'right': 'Right'}),
                              _f('answer', 'Answer', 'text', max_length=40, optional=True),
                          ]),
                          _f('size', 'Picture size', 'choice', choices=['s', 'm', 'l'], default='m', optional=True, labels=SIZE_LABELS),
                      ]},
    'column_sum': {'label': 'Column sum', 'group': 'diagrams',
                   'hint': 'Numbers lined up by place value to add, take away or multiply, with boxes for the answer.',
                   'fields': [
                       _c('numbers', 'Numbers (top to bottom)', 'text_list', max=4),
                       _f('operation', 'Sum', 'choice', choices=['+', '-', '×'], default='+', optional=True,
                          labels={'+': 'Add (+)', '-': 'Take away (−)', '×': 'Multiply (×)'}),
                       _f('carry', 'Carry / borrow boxes', 'bool', default=False, optional=True),
                       _f('answer_boxes', 'Boxes for the answer', 'bool', default=True, optional=True),
                       _c('answer', 'Answer', 'text', max_length=12, optional=True,
                          help='Leave empty: the app works it out for the answer key.'),
                   ]},
    'long_division': {'label': 'Long division', 'group': 'diagrams', 'hint': 'A division bracket with space for the working.',
                      'fields': [
                          _c('dividend', 'Number to divide', 'text', max_length=7),
                          _c('divisor', 'Divide by', 'text', max_length=3),
                          _f('lines', 'Lines for working', 'int', min=0, max=10, default=3, optional=True),
                          _c('answer', 'Answer', 'text', max_length=20, optional=True,
                             help='Leave empty: the app works it out for the answer key.'),
                      ]},
    'sort_groups': {'label': 'Sort into groups', 'group': 'answers',
                    'hint': 'Headed boxes (living / non-living...) to sort the given items into.',
                    'fields': [
                        _c('groups', 'Group headings', 'text_list', max=4),
                        _c('entries', 'Items to sort', 'list', max=MAX_ENTRIES, fields=ENTRY_FIELDS),
                        _f('layout', 'Look', 'choice', choices=['columns', 'boxes'], default='columns', optional=True,
                           labels={'columns': 'One table with a column per group', 'boxes': 'A box per group'}),
                        _f('lines', 'Lines in each group', 'int', min=1, max=12, default=4, optional=True),
                        _c('answer', 'Group of each item', 'int_list', min_value=0, max_value=3, max=MAX_ENTRIES, optional=True),
                    ]},
    # --- Wave 3 (docs/QUESTION_PARTS_PHASE6.md), batch 6a ---
    'legend': {'label': 'Key', 'group': 'content', 'hint': 'What each picture stands for ("apple = 2 apples"), for pictographs and maps.',
               'fields': [
                   _c('title', 'Title', 'text', max_length=40, optional=True, help='Leave empty for "Key".'),
                   _c('rows', 'Rows', 'list', max=MAX_LEGEND, fields=[
                       _f('picture', 'Picture', 'picture'),
                       _f('text', 'Stands for', 'text', max_length=60),
                   ]),
                   _f('style', 'Border', 'choice', choices=FRAME_STYLES, default='solid', optional=True, labels=FRAME_LABELS),
               ]},
    'venn': {'label': 'Venn diagram', 'group': 'diagrams',
             'hint': '2 or 3 overlapping circles; items printed in their place, or listed to sort into the circles.',
             'fields': [
                 _c('circles', 'Circle names (2 or 3)', 'text_list', max=3),
                 _c('entries', 'Items', 'list', max=MAX_VENN, fields=[
                     _f('text', 'Item', 'text', max_length=40),
                     _f('region', 'Belongs in', 'choice', choices=VENN_REGIONS, optional=True, labels=VENN_LABELS),
                     _f('given', 'Print it in its place', 'bool', optional=True),
                 ]),
             ]},
    'flow': {'label': 'Flow or cycle', 'group': 'diagrams',
             'hint': 'Boxes joined by arrows: steps, a food chain, the water cycle. Leave some boxes for the child.',
             'fields': [
                 _c('steps', 'Boxes', 'list', max=MAX_STEPS, fields=[
                     _f('text', 'Text', 'text', max_length=60, optional=True),
                     _f('blank', 'Leave empty for the child (the text is the answer)', 'bool', optional=True),
                 ]),
                 _f('layout', 'Look', 'choice', choices=['line', 'down', 'cycle'], default='line', optional=True,
                    labels={'line': 'Across the page', 'down': 'Down the page', 'cycle': 'In a circle (a cycle)'}),
             ]},
    'timeline': {'label': 'Timeline', 'group': 'diagrams',
                 'hint': 'A line with dates and what happened; leave a date or an event empty for the child.',
                 'fields': [
                     _c('events', 'Events', 'list', max=MAX_EVENTS, fields=[
                         _f('date', 'Date or year', 'text', max_length=20, optional=True),
                         _f('text', 'What happened', 'text', max_length=60, optional=True),
                         _f('blank', 'Leave empty', 'choice', choices=['none', 'date', 'text'], optional=True,
                            labels={'none': 'Nothing', 'date': 'The date', 'text': 'What happened'}),
                     ]),
                 ]},
    'mind_map': {'label': 'Mind map', 'group': 'diagrams', 'hint': 'A word in the middle with branches around it.',
                 'fields': [
                     _c('centre', 'In the middle', 'text', max_length=40),
                     _c('branches', 'Branches', 'list', max=MAX_BRANCHES, fields=[
                         _f('text', 'Text', 'text', max_length=40, optional=True),
                         _f('blank', 'Leave empty for the child (the text is the answer)', 'bool', optional=True),
                         _f('more', 'Smaller words under it', 'text_list', max=3, optional=True),
                     ]),
                 ]},
    # --- Wave 3, batch 6b ---
    'number_bond': {'label': 'Number bond', 'group': 'diagrams',
                    'hint': 'A whole joined to its parts in circles; one circle is left empty for the child.',
                    'fields': [
                        _c('whole', 'Whole', 'text', max_length=8, optional=True),
                        _c('pieces', 'Parts (2 or 3)', 'text_list', max=3),
                        _f('missing', 'Empty circle', 'choice', choices=['whole', 'part1', 'part2', 'part3'], default='whole',
                           optional=True, labels={'whole': 'The whole', 'part1': 'Part 1', 'part2': 'Part 2', 'part3': 'Part 3'}),
                        _f('layout', 'Look', 'choice', choices=['down', 'across'], default='down', optional=True,
                           labels={'down': 'Whole on top', 'across': 'Whole on the left'}),
                        _c('answer', 'Answer', 'text', max_length=8, optional=True,
                           help='Leave empty: the app works it out for the answer key.'),
                    ]},
    'bar_model': {'label': 'Bar model', 'group': 'diagrams',
                  'hint': 'A bar split into parts with the total under it; type ? for the number to find.',
                  'fields': [
                      _c('pieces', 'Parts of the bar', 'list', max=6, fields=[
                          _f('value', 'Number (or ?)', 'text', max_length=8, optional=True),
                          _f('label', 'Name', 'text', max_length=30, optional=True),
                      ]),
                      _c('total', 'Total (or ?)', 'text', max_length=8, optional=True),
                      _c('answer', 'Answer', 'text', max_length=8, optional=True,
                         help='Leave empty: the app works it out for the answer key.'),
                  ]},
    'graph': {'label': 'Graph', 'group': 'diagrams',
              'hint': 'A bar graph, pictograph, dot plot or empty grid; leave some bars for the child to draw.',
              'fields': [
                  _f('style', 'Graph', 'choice', choices=['bar', 'pictograph', 'dot', 'grid'], default='bar', optional=True,
                     labels={'bar': 'Bar graph', 'pictograph': 'Pictograph', 'dot': 'Dot plot', 'grid': 'Empty grid to plot on'}),
                  _c('title', 'Title', 'text', max_length=60, optional=True),
                  _c('rows', 'Data', 'list', max=MAX_GRAPH_ROWS, fields=[
                      _f('label', 'Name', 'text', max_length=20),
                      _f('value', 'Value', 'int', min=0, max=1000, optional=True),
                      _f('child', 'Left for the child to draw', 'bool', optional=True),
                  ]),
                  _c('x_title', 'Title along the bottom', 'text', max_length=40, optional=True),
                  _c('y_title', 'Title up the side', 'text', max_length=40, optional=True),
                  _f('step', 'Scale step', 'int', min=1, max=500, optional=True, help='Leave empty to choose by itself.'),
                  _c('picture', 'Picture (pictograph)', 'picture', optional=True),
                  _f('per_picture', 'Each picture stands for', 'int', min=1, max=100, default=1, optional=True),
              ]},
    # --- Wave 3, batch 6c ---
    'word_search': {'label': 'Word search', 'group': 'puzzles',
                    'hint': 'Words hidden in a grid of letters (English or Urdu); the app hides them.',
                    'fields': [
                        _c('words', 'Words to hide', 'text_list', max=MAX_PUZZLE_WORDS),
                        _f('size', 'Grid size', 'int', min=6, max=15, default=10, optional=True),
                        _f('level', 'Words run', 'choice', choices=['easy', 'medium', 'hard'], default='easy', optional=True,
                           labels={'easy': 'Across and down', 'medium': 'Across, down and slanting',
                                   'hard': 'Every way, backwards too'}),
                        _f('seed', 'Shuffle', 'int', min=0, max=100000, optional=True),
                    ]},
    'crossword': {'label': 'Crossword', 'group': 'puzzles',
                  'hint': 'Words with clues; the app fits them into a numbered grid.',
                  'fields': [
                      _c('entries', 'Words and clues', 'list', max=MAX_PUZZLE_WORDS, fields=[
                          _f('word', 'Word', 'text', max_length=15),
                          _f('clue', 'Clue', 'text', max_length=120),
                      ]),
                      _f('seed', 'Shuffle', 'int', min=0, max=100000, optional=True),
                  ]},
    'cut_strip': {'label': 'Cut and paste', 'group': 'answers',
                  'hint': 'Pieces to cut out along a dashed line and paste into boxes in the right order.',
                  'fields': [
                      _c('pieces', 'Pieces, in the right order', 'list', max=MAX_ENTRIES, fields=ENTRY_FIELDS),
                      _c('labels', 'Names under the paste boxes', 'text_list', max=MAX_ENTRIES, optional=True),
                      _f('shuffle', 'Mix the pieces when printing', 'bool', default=True, optional=True),
                  ]},
}

GROUPS = [
    {'id': 'layout', 'label': 'Layout'},
    {'id': 'content', 'label': 'Text and pictures'},
    {'id': 'answers', 'label': 'Answer spaces'},
    {'id': 'diagrams', 'label': 'Diagrams and maths'},
    {'id': 'puzzles', 'label': 'Puzzles'},
]

# Parts whose answer the answer key and the question bank read.
ANSWER_KINDS = {'blanks', 'shape_label', 'writing', 'answer_box', 'answer_line', 'options', 'true_false', 'columns', 'table',
                'tiles', 'mark_items', 'ordering', 'sort_groups', 'label_picture', 'column_sum', 'long_division',
                'venn', 'flow', 'timeline', 'mind_map', 'number_bond', 'bar_model', 'graph', 'word_search', 'crossword',
                'cut_strip'}
# Parts drawn as a picture (a scene): in Word they are pictures, everything else is editable text.
DRAWN_KINDS = {'shape_label', 'outline', 'letter_rows', 'picture_repeat', 'compare', 'decoration',
               'trace', 'label_picture', 'column_sum', 'long_division', 'venn', 'flow', 'timeline', 'mind_map',
               'number_bond', 'bar_model', 'graph', 'word_search', 'crossword'}


def content_fields(kind: str) -> List[str]:
    return [f['name'] for f in (PART_KINDS.get(kind) or {}).get('fields', []) if f.get('content')]


def parts_for_api() -> List[Dict[str, Any]]:
    return [{'kind': name, 'label': spec['label'], 'group': spec['group'], 'hint': spec['hint'],
             'fields': spec['fields'] + COMMON_FIELDS} for name, spec in PART_KINDS.items()]


# ---------------------------------------------------------------- walking the tree

def child_lists(part: Dict[str, Any]) -> List[List[Any]]:
    """The lists of parts a layout part holds (a list's template excluded: it is reached through its items)."""
    kind = part.get('kind')
    if kind in ('row', 'frame'):
        return [part.get('children') or []]
    if kind == 'columns':
        return [column for column in (part.get('columns') or []) if isinstance(column, list)]
    if kind == 'card':
        return [section for section in (part.get('sections') or []) if isinstance(section, list)]
    if kind == 'table':
        return [cell.get('parts') or [] for row in (part.get('cells') or []) if isinstance(row, list)
                for cell in row if isinstance(cell, dict)]
    return []


def _template_parts(parts: List[Any]) -> Iterator[Dict[str, Any]]:
    for part in parts or []:
        if isinstance(part, dict):
            yield part
            for inner in child_lists(part):
                yield from _template_parts(inner)


def table_cells(part: Dict[str, Any]) -> List[List[Any]]:
    """A table's rows of cells; one saved with only its size is a blank grid."""
    rows = [r for r in part.get('cells') or [] if isinstance(r, list)]
    if rows:
        return rows
    size = (part.get('rows'), part.get('cols'))
    if not all(_is_int(n) and n > 0 for n in size):
        return []
    return [[{'parts': []} for _ in range(min(size[1], 20))] for _ in range(min(size[0], 60))]


def resolve_item(template: List[Any], item: Any) -> List[Dict[str, Any]]:
    """A copy of ``template`` with one item's content put into its parts (looked up by part id)."""
    parts = deepcopy([p for p in template or [] if isinstance(p, dict)])
    values = item if isinstance(item, dict) else {}
    for part in _template_parts(parts):
        given = values.get(part.get('id'))
        if isinstance(given, dict):
            for name in content_fields(part.get('kind')):
                if name in given:
                    part[name] = deepcopy(given[name])
    return parts


def list_items(part: Dict[str, Any]) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    """(item, resolved parts) for each item of a list part."""
    template = part.get('template') or []
    return [(item, resolve_item(template, item)) for item in (part.get('items') or []) if isinstance(item, dict)]


def walk(parts: List[Any]) -> Iterator[Dict[str, Any]]:
    """Every part in print order, list items resolved."""
    for part in parts or []:
        if not isinstance(part, dict):
            continue
        yield part
        if part.get('kind') == 'list':
            for _item, resolved in list_items(part):
                yield from walk(resolved)
        for inner in child_lists(part):
            yield from walk(inner)


def block_parts(block: Dict[str, Any]) -> List[Any]:
    data = block.get('data') if isinstance(block.get('data'), dict) else {}
    parts = data.get('parts')
    return parts if isinstance(parts, list) else []


def first_list(block: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The question's numbered list: the first part when it is one (that is what gets bank questions and marks
    per part)."""
    parts = block_parts(block)
    return parts[0] if parts and isinstance(parts[0], dict) and parts[0].get('kind') == 'list' else None


def is_or_list(part: Dict[str, Any]) -> bool:
    """A list printed as "a ... OR b ...": the child answers one of its parts."""
    return part.get('kind') == 'list' and part.get('or_between') is True


def counted_items(block: Dict[str, Any]) -> int:
    holder = first_list(block)
    if holder is None:
        return 0
    count = len([i for i in holder.get('items') or [] if isinstance(i, dict)])
    if is_or_list(holder) and count > 1:
        return 1
    attempt = holder.get('attempt')
    return attempt if isinstance(attempt, int) and not isinstance(attempt, bool) and 0 < attempt < count else count


def structure_count(block: Dict[str, Any]) -> Optional[int]:
    """The Structure step's "parts" for a parts question: list items, else the entries of the first layout."""
    parts = block_parts(block)
    if not parts or not isinstance(parts[0], dict):
        return None
    first = parts[0]
    if first.get('kind') == 'list':
        return len([i for i in first.get('items') or [] if isinstance(i, dict)])
    if first.get('kind') == 'row':
        return len(first.get('children') or [])
    if first.get('kind') == 'columns':
        columns = [c for c in first.get('columns') or [] if isinstance(c, list)]
        return len(columns[0]) if columns else 0
    if first.get('kind') == 'table':
        return first.get('rows') if isinstance(first.get('rows'), int) else None
    return None


# ---------------------------------------------------------------- checks

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _label(part: Dict[str, Any]) -> str:
    spec = PART_KINDS.get(part.get('kind')) or {}
    name = spec.get('label') or str(part.get('kind'))
    return f'{name} ({part["id"]})' if isinstance(part.get('id'), str) and part['id'] else name


class _Checker:
    def __init__(self, to_fill: Optional[List[str]]):
        self.errors: List[str] = []
        self.to_fill = to_fill
        self.count = 0
        self.ids: set = set()
        # Off while a list's items are checked: their parts are copies of the design and share its ids.
        self.record = True

    def fill(self, path: str):
        if self.to_fill is not None:
            self.to_fill.append(path)

    def parts(self, parts: Any, path: str, depth: int, in_template: bool = False, seen_ids: bool = True) -> None:
        if not isinstance(parts, list):
            self.errors.append(f'{path}: must be a list of parts.')
            return
        for part in parts:
            self.part(part, path, depth, in_template, seen_ids)

    def part(self, part: Any, path: str, depth: int, in_template: bool, seen_ids: bool) -> None:
        if not isinstance(part, dict):
            self.errors.append(f'{path}: each part must be an object.')
            return
        kind = part.get('kind')
        spec = PART_KINDS.get(kind)
        if spec is None:
            self.errors.append(f"{path or 'A part'}: unknown part kind '{kind}'.")
            return
        here = f'{path} {_label(part)}'.strip()
        part_id = part.get('id')
        if part_id is not None and (not isinstance(part_id, str) or not part_id or len(part_id) > 40):
            self.errors.append(f'{here}: the id must be short text.')
        elif isinstance(part_id, str) and seen_ids and self.record:
            if part_id in self.ids:
                self.errors.append(f"{here}: the id '{part_id}' is used twice.")
            self.ids.add(part_id)
        if in_template and not part_id:
            self.errors.append(f'{here}: every part in a numbered design needs an id.')
        if kind in LAYOUT_KINDS:
            depth += 1
            if depth > MAX_DEPTH:
                self.errors.append(f'{here}: parts can be inside each other at most {MAX_DEPTH} deep.')
                return
        if not in_template:
            self.count += 1
            if self.count == MAX_PARTS + 1:
                self.errors.append(f'A question can have at most {MAX_PARTS} parts.')
        optional_part = part.get('optional') is True
        for field in COMMON_FIELDS:
            self.field(field, part.get(field['name']), here, part, depth, in_template, optional_part)
        for field in spec['fields']:
            # A design's content comes from its items: an empty content field there is not a gap.
            if in_template and field.get('content') and part.get(field['name']) is None:
                continue
            self.field(field, part.get(field['name']), here, part, depth, in_template, optional_part)
        self.cross_checks(part, here)

    def field(self, field, value, here, part, depth, in_template, optional_part) -> None:
        from .registry import _check_field
        kind = field['kind']
        path = f'{here}: {field["label"]}'
        may_be_empty = field.get('optional') or optional_part or 'default' in field
        # An empty list is a gap still to fill, like empty text (an old draft's choice question with no options yet).
        # A table with a size and no cells is a blank grid to write in (Playgroup papers), not a gap.
        if kind == 'cells' and not value and table_cells(part):
            return
        if (kind in OWN_KINDS or kind in ('list', 'text_list')) and (value is None or value == []):
            if not may_be_empty:
                self.fill(path)
            return
        if kind == 'parts':
            if not isinstance(value, list):
                self.errors.append(f'{path}: must be a list of parts.')
                return
            design = part.get('kind') == 'list' and field['name'] == 'template'
            self.parts(value, here, depth, in_template=in_template or design, seen_ids=not in_template)
            return
        if kind == 'items':
            self.items(part, value, here, depth)
            return
        if kind == 'columns':
            if not isinstance(value, list) or not all(isinstance(c, list) for c in value):
                self.errors.append(f'{path}: must be a list of columns.')
                return
            count = part.get('count') if part.get('count') in (2, 3) else 2
            if len(value) != count:
                self.errors.append(f'{path}: needs {count} columns.')
            for index, column in enumerate(value, start=1):
                if not column:
                    self.fill(f'{path} {index}')
                self.parts(column, f'{here} column {index},', depth, in_template)
            return
        if kind == 'sections':
            if not isinstance(value, list) or not all(isinstance(s, list) for s in value):
                self.errors.append(f'{path}: must be a list of sections.')
                return
            if len(value) > field.get('max', 3):
                self.errors.append(f"{path}: can have at most {field['max']} sections.")
            for index, section in enumerate(value, start=1):
                self.parts(section, f'{here} section {index},', depth, in_template)
            return
        if kind == 'cells':
            rows, cols = part.get('rows'), part.get('cols')
            if not isinstance(value, list) or not all(isinstance(r, list) for r in value):
                self.errors.append(f'{path}: must be rows of cells.')
                return
            if _is_int(rows) and len(value) != rows or _is_int(cols) and any(len(r) != cols for r in value):
                self.errors.append(f'{path}: must have {rows} rows of {cols} cells.')
                return
            for r, row in enumerate(value, start=1):
                for c, cell in enumerate(row, start=1):
                    if not isinstance(cell, dict):
                        self.errors.append(f'{path} row {r}, column {c}: must be an object.')
                        continue
                    if cell.get('answer') is not None and not isinstance(cell.get('answer'), str):
                        self.errors.append(f'{path} row {r}, column {c}: the answer must be text.')
                    self.parts(cell.get('parts') or [], f'{here} row {r}, column {c},', depth, in_template)
            return
        if kind == 'links':
            if not isinstance(value, list) or not all(
                    isinstance(link, list) and len(link) == 2 and all(
                        isinstance(end, list) and len(end) == 2 and all(_is_int(n) and n >= 0 for n in end) for end in link)
                    for link in value):
                self.errors.append(f'{path}: each match must be [[column, row], [column, row]].')
            return
        if kind in ('int_list', 'number_list', 'choice_list'):
            ok_item = {
                'int_list': lambda v: _is_int(v) and field.get('min_value', v) <= v <= field.get('max_value', v),
                'number_list': lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
                and field.get('min_value', v) <= v <= field.get('max_value', v),
                'choice_list': lambda v: v in field['choices'],
            }[kind]
            if not isinstance(value, list) or not all(ok_item(v) for v in value):
                self.errors.append(f'{path}: has a value out of range.')
            elif len(value) > field.get('max', MAX_LIST_ITEMS):
                self.errors.append(f"{path}: can have at most {field['max']} entries.")
            return
        if kind == 'cell_map':
            if not isinstance(value, dict) or not all(
                    isinstance(k, str) and _cell_key(k) and isinstance(v, (str, int, float)) and not isinstance(v, bool)
                    for k, v in value.items()):
                self.errors.append(f'{path}: cells must be given as "row,column": text.')
            return
        if may_be_empty:
            field = dict(field, optional=True)
        _check_field(field, value, path, self.errors, self.to_fill)

    def items(self, part, value, here, depth) -> None:
        path = f'{here}: Parts'
        if value is None or value == []:
            self.fill(path)
            return
        if not isinstance(value, list) or not all(isinstance(i, dict) for i in value):
            self.errors.append(f'{path}: must be a list of objects.')
            return
        if len(value) > MAX_LIST_ITEMS:
            self.errors.append(f'{path}: can have at most {MAX_LIST_ITEMS} entries.')
            return
        template = part.get('template') if isinstance(part.get('template'), list) else []
        known = {p.get('id') for p in _template_parts(template)}
        recording, self.record = self.record, False
        for index, item in enumerate(value, start=1):
            unknown = [k for k in item if k not in known and k not in ITEM_KEYS]
            if unknown:
                self.errors.append(f"{here} part {index}: '{unknown[0]}' is not a part of the design.")
            if item.get('marks') is not None and (isinstance(item['marks'], bool) or not isinstance(item['marks'], (int, float))
                                                  or item['marks'] < 0):
                self.errors.append(f'{here} part {index}: marks must be a number, zero or more.')
            self.parts(resolve_item(template, item), f'{here} part {index},', depth, seen_ids=False)
        self.record = recording
        attempt = part.get('attempt')
        if _is_int(attempt) and attempt > len(value):
            self.errors.append(f'{here}: Attempt any: cannot be more than the number of parts.')
        if part.get('or_between') is True:
            if _is_int(attempt):
                self.errors.append(f'{here}: use either "Attempt any" or "OR between the parts", not both.')
            if len(value) < 2:
                self.errors.append(f'{here}: OR between the parts needs at least 2 parts.')

    def cross_checks(self, part, here) -> None:
        kind = part.get('kind')
        if kind == 'options':
            options = part.get('options') if isinstance(part.get('options'), list) else []
            answer = part.get('answer')
            if isinstance(answer, list) and any(_is_int(a) and a >= len(options) for a in answer):
                self.errors.append(f'{here}: a correct option is not one of the options.')
        if kind == 'column_sum':
            numbers = part.get('numbers') if isinstance(part.get('numbers'), list) else []
            if any(not str(n).strip().isdigit() or len(str(n).strip()) > 7 for n in numbers if str(n).strip()):
                self.errors.append(f'{here}: each number must be digits only, at most 7.')
        if kind == 'long_division':
            for name, most in (('dividend', 7), ('divisor', 3)):
                value = str(part.get(name) or '').strip()
                if value and (not value.isdigit() or len(value) > most):
                    self.errors.append(f'{here}: {name.replace("dividend", "the number to divide").replace("divisor", "divide by")} must be digits only.')
            if str(part.get('divisor') or '').strip().isdigit() and int(str(part['divisor']).strip()) == 0:
                self.errors.append(f'{here}: cannot divide by 0.')
        if kind in ('mark_items', 'ordering', 'sort_groups'):
            entries = part.get('entries') if isinstance(part.get('entries'), list) else []
            answer = part.get('answer') if isinstance(part.get('answer'), list) else []
            if kind == 'mark_items' and any(_is_int(a) and a >= len(entries) for a in answer):
                self.errors.append(f'{here}: a right item is not one of the items.')
            if kind != 'mark_items' and len(answer) > len(entries):
                self.errors.append(f'{here}: there are more answers than items.')
            if kind == 'ordering' and any(_is_int(a) and a > len(entries) for a in answer):
                self.errors.append(f'{here}: a place is past the number of items.')
            groups = part.get('groups') if isinstance(part.get('groups'), list) else []
            if kind == 'sort_groups' and any(_is_int(a) and a >= len(groups) for a in answer):
                self.errors.append(f'{here}: an item is put in a group that is not there.')
        if kind in ('word_search', 'crossword'):
            from .parts_puzzles import unplaced
            left_out = unplaced(part)
            if left_out:
                # Still to fill, not a mistake: the draft saves, but it will not print until the teacher changes the
                # words or presses Shuffle.
                self.fill(f'{here}: these words do not fit, change them or press Shuffle: {", ".join(left_out)}')
        if kind == 'number_bond':
            parts = part.get('pieces') if isinstance(part.get('pieces'), list) else []
            if len(parts) == 1:
                self.errors.append(f'{here}: needs 2 or 3 parts.')
            missing = part.get('missing') or 'whole'
            if missing.startswith('part') and parts and int(missing[-1]) > len(parts):
                self.errors.append(f'{here}: the empty circle is a part that is not there.')
        if kind == 'bar_model':
            values = [str((p or {}).get('value') or '').strip() for p in part.get('pieces') or [] if isinstance(p, dict)]
            values.append(str(part.get('total') or '').strip())
            if values.count('?') > 1:
                self.errors.append(f'{here}: only one number can be "?".')
        if kind == 'graph' and part.get('style') == 'pictograph' and part.get('rows') and not part.get('picture'):
            self.fill(f'{here}: Picture (pictograph)')
        if kind == 'venn':
            circles = len(part.get('circles') or []) if isinstance(part.get('circles'), list) else 0
            if circles and circles not in (2, 3):
                self.errors.append(f'{here}: needs 2 or 3 circles.')
            for entry in part.get('entries') or []:
                region = entry.get('region') if isinstance(entry, dict) else None
                if circles == 2 and isinstance(region, str) and '3' in region:
                    self.errors.append(f'{here}: an item is put in circle 3, but there are only 2 circles.')
                    break
        if kind == 'columns':
            columns = part.get('columns') if isinstance(part.get('columns'), list) else []
            for link in part.get('answer') or []:
                try:
                    for column, row in link:
                        if column >= len(columns) or row >= len(columns[column]):
                            raise IndexError
                except (TypeError, ValueError, IndexError):
                    self.errors.append(f'{here}: a match points at an entry that is not there.')
                    break


def _cell_key(key: str) -> bool:
    bits = key.split(',')
    return len(bits) == 2 and all(b.strip().isdigit() and int(b) >= 1 for b in bits)


def validate_parts_block(block: Dict[str, Any], to_fill: Optional[List[str]] = None) -> List[str]:
    """Problems in a ``custom`` block's parts; with ``to_fill``, empty required values are listed there instead."""
    data = block.get('data')
    if not isinstance(data, dict):
        return ['has no data.']
    parts = data.get('parts')
    if parts is None or parts == []:
        if to_fill is not None:
            to_fill.append('Parts')
            return []
        return ['has no parts.']
    if block.get('design') is not None and (not isinstance(block['design'], str) or len(block['design']) > 60):
        return ['the design must be a short name.']
    checker = _Checker(to_fill)
    checker.parts(parts, '', 0)
    return checker.errors


def item_to_fill(list_part: Dict[str, Any], item: Dict[str, Any]) -> bool:
    """Whether one item of a list is still empty somewhere (not copied into the question bank yet)."""
    to_fill: List[str] = []
    checker = _Checker(to_fill)
    checker.parts(resolve_item(list_part.get('template') or [], item), '', 1, seen_ids=False)
    return bool(to_fill)


# ---------------------------------------------------------------- tidying

def _next_id(used: set) -> str:
    n = len(used) + 1
    while f'p{n}' in used:
        n += 1
    used.add(f'p{n}')
    return f'p{n}'


def normalize_parts(parts: List[Any]) -> List[Any]:
    """Gives every part outside a list design an id (the editor, the answer key and the scan all point at parts by
    id). A list design's parts must already have theirs, since its items refer to them."""
    parts = deepcopy(parts)
    used = {p.get('id') for p in walk_raw(parts) if isinstance(p.get('id'), str)}

    def visit(items: List[Any]):
        for part in items or []:
            if not isinstance(part, dict):
                continue
            if not isinstance(part.get('id'), str) or not part['id']:
                part['id'] = _next_id(used)
            for inner in child_lists(part):
                visit(inner)
    visit(parts)
    # The editors add and remove rows in ``cells``, so a blank grid gets its empty ones.
    for part in walk_raw(parts):
        if part.get('kind') == 'table' and not part.get('cells') and table_cells(part):
            part['cells'] = table_cells(part)
    return parts


def walk_raw(parts: List[Any]) -> Iterator[Dict[str, Any]]:
    """Every part as saved (list templates once, items not expanded)."""
    for part in parts or []:
        if isinstance(part, dict):
            yield part
            if part.get('kind') == 'list':
                yield from walk_raw(part.get('template') or [])
            for inner in child_lists(part):
                yield from walk_raw(inner)


# ---------------------------------------------------------------- saved designs

def strip_content(parts: List[Any]) -> List[Any]:
    """A question's design without its content (user decision 4, Phase 2): content fields are emptied, list items
    are kept as empty items and table cells, columns and sections keep their count, so "5 rows" stays 5 rows.
    Matches, answers and bank links go."""
    out = []
    for part in deepcopy(parts or []):
        if not isinstance(part, dict):
            continue
        kind = part.get('kind')
        for name in content_fields(kind):
            if name in ('items', 'columns', 'cells'):
                continue
            part.pop(name, None)
        if kind == 'list':
            part['template'] = strip_content(part.get('template') or [])
            part['items'] = [{} for i in part.get('items') or [] if isinstance(i, dict)]
        elif kind in ('row', 'frame'):
            part['children'] = strip_content(part.get('children') or [])
        elif kind == 'card':
            part['sections'] = [strip_content(s) for s in part.get('sections') or [] if isinstance(s, list)]
        elif kind == 'columns':
            part['columns'] = [strip_content(c) for c in part.get('columns') or [] if isinstance(c, list)]
        elif kind == 'table':
            part['cells'] = [[{'parts': strip_content((cell or {}).get('parts') or [])} if isinstance(cell, dict) else {}
                              for cell in row] for row in part.get('cells') or [] if isinstance(row, list)]
        out.append(part)
    return out
